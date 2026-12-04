import asyncio, functools, json, logging, os, pathlib, secrets, ssl, threading, time, urllib.parse
import tornado.httpclient, tornado.httpserver, tornado.ioloop, tornado.web, tornado.websocket
from monitor import Monitor,meminfo,GIB
from scheduler import BASE, Scheduler
import network,wifi
from accounts import Accounts,ADMIN,issue_session
from durability import atomic_bytes
from npu_jobs import NPUJobs
from npu_job_api import internal_handler,kernel_alive
from npu_kernel_bootstrap import bootstrap_idle
from scheduler import npu_resource_reason

HERE=pathlib.Path(__file__).resolve().parent
monitor=Monitor();scheduler=Scheduler(monitor)
accounts=Accounts(BASE)
def task_resource_reason():
    memory=meminfo();reserve=max(512*1024**2,memory['MemTotal']-scheduler.pool*GIB)
    if memory['MemAvailable']<reserve:
        percent=100*(1-memory['MemAvailable']/memory['MemTotal'])
        return '整机实际内存占用 %.1f%%，可用内存不足系统预留，等待释放'%percent
    return npu_resource_reason(monitor.snapshot(),0)

npu_jobs=NPUJobs(BASE/'npu-jobs.json',can_run=lambda:not task_resource_reason(),resource_reason=task_resource_reason)

def npu_job_loop():
    last_bootstrap=0
    while True:
        try:
            npu_jobs.reap(lambda project,kernel,pid=None:kernel_alive(scheduler,project,kernel,pid))
            npu_jobs.dispatch()
            if time.monotonic()-last_bootstrap>15:
                last_bootstrap=time.monotonic();bootstrap_idle(scheduler,npu_jobs)
        except Exception:logging.exception('NPU task scheduler')
        time.sleep(2)

def secret(name):
    p=BASE/name
    if not p.exists():atomic_bytes(p,secrets.token_urlsafe(64).encode())
    return p.read_text().strip()

def safe_next(value):
    return value if isinstance(value,str) and value.startswith('/') and not value.startswith('//') and '\\' not in value and not any(ord(c)<32 or ord(c)==127 for c in value) else '/'

class Base(tornado.web.RequestHandler):
    def get_current_user(self):
        v=self.get_secure_cookie('edge_session',max_age_days=.5)
        user=v.decode() if v else None
        return user if user and accounts.exists(user) else None
    def set_default_headers(self):
        self.set_header('X-Content-Type-Options','nosniff');self.set_header('Referrer-Policy','same-origin')
        self.set_header('Cache-Control','no-store')
        self.set_header('X-Frame-Options','SAMEORIGIN')
    def prepare(self):
        if not self.current_user and self.request.path not in ('/login','/certificate.pem'):
            if self.request.path.startswith('/api/'):raise tornado.web.HTTPError(401,reason='请先登录')
            self.redirect('/login?next='+urllib.parse.quote(self.request.uri,safe=''));self.finish()
    def json_body(self):
        try:return json.loads(self.request.body or b'{}')
        except ValueError:raise tornado.web.HTTPError(400,reason='无效的 JSON')
    def write_error(self,status_code,**kwargs):
        if self.request.path.startswith('/api/'):
            self.set_header('Content-Type','application/json; charset=UTF-8')
            self.finish(json.dumps({'error':self._reason},ensure_ascii=False))
        else:super().write_error(status_code,**kwargs)

class Login(Base):
    failures={}
    def page(self,error=''):
        self.render('login.html',error=error,next_path=safe_next(self.get_argument('next','/')))
    def get(self):self.page()
    async def post(self):
        ip=self.request.remote_ip;now=time.time()
        times=[t for t in self.failures.get(ip,[]) if now-t<300]
        if len(times)>=5:self.set_status(429);self.page('尝试次数过多，请 5 分钟后重试');return
        user=self.get_body_argument('username','');password=self.get_body_argument('password','')
        ok=await asyncio.to_thread(accounts.authenticate,user,password)
        if not ok:
            self.failures[ip]=times+[now];self.set_status(403);self.page('账号或密码错误');return
        self.failures.pop(ip,None)
        issue_session(self,user)
        self.redirect(safe_next(self.get_body_argument('next','/')))

class Logout(Base):
    def post(self):self.clear_cookie('edge_session');self.write({'ok':True})

class Home(Base):
    def get(self):
        _=self.xsrf_token
        self.render('index.html')

class DevicePage(Base):
    def get(self):
        _=self.xsrf_token
        self.render('device.html')

class WifiPage(Base):
    def get(self):
        _=self.xsrf_token
        self.render('wifi.html')

class AlarmPage(Base):
    def get(self,event_id=None):
        _=self.xsrf_token
        self.render('alarms.html')

class API(Base):
    async def get(self,route):
        if route=='state':self.write(dict(device=monitor.snapshot(),user=self.current_user,admin=self.current_user==ADMIN,**(await asyncio.to_thread(scheduler.snapshot,self.current_user))))
        elif route=='npu-jobs':self.write(npu_jobs.snapshot(owner=None if self.current_user==ADMIN else self.current_user))
        elif route=='alarms':self.write(dict(user=self.current_user,**monitor.alarm_center.snapshot()))
        elif route=='network':
            self.write(await asyncio.to_thread(network.read))
        elif route=='wifi':self.write(await asyncio.to_thread(wifi.status))
        elif route=='accounts':
            if self.current_user!=ADMIN:raise tornado.web.HTTPError(403)
            self.write({'users':accounts.list()})
        else:raise tornado.web.HTTPError(404)
    async def post(self,route):
        data=self.json_body()
        try:
            if route.startswith(('settings/','network/','wifi/','accounts')):
                if self.current_user!=ADMIN:raise tornado.web.HTTPError(403,reason='此操作需要管理员账号')
            if route=='accounts':await asyncio.to_thread(accounts.create,data.get('username',''),data.get('password',''));self.write({'ok':True});return
            if route=='accounts/delete':
                user=data.get('username')
                if user==ADMIN or user not in accounts.list() or data.get('confirm')!=user:raise ValueError('请确认要删除的学生账号')
                with scheduler.lock:
                    projects=[p for p in scheduler.state['projects'] if p.get('owner')==user]
                    if any(p['status']=='starting' for p in projects):raise ValueError('该账号的实验正在启动，请稍后重试')
                for p in projects:
                    if p['status'] not in ('stopped','error'):await asyncio.to_thread(scheduler.stop,p['id'])
                await asyncio.to_thread(scheduler.retire_owner,user)
                await asyncio.to_thread(accounts.delete,user)
                self.write({'ok':True});return
            if route=='projects':
                if type(data.get('npu',False)) is not bool:raise ValueError('无效的 NPU 选项')
                ident=await asyncio.to_thread(scheduler.create,data.get('name',''),data.get('group','自主实验项目'),data.get('npu',False),data.get('gb',2),self.current_user,resource_pack=data.get('resource_pack'))
                self.write({'ok':True,'id':ident});return
            if route=='settings/pool':await asyncio.to_thread(scheduler.set_pool,data.get('gb'));self.write({'ok':True});return
            if route=='network/apply':self.write(await asyncio.to_thread(network.apply,data));return
            if route=='wifi/scan':self.write(await asyncio.to_thread(wifi.scan,data));return
            if route=='wifi/connect':self.write(await asyncio.to_thread(wifi.connect,data));return
            if route=='wifi/disconnect':self.write(await asyncio.to_thread(wifi.disconnect,data));return
            if route=='network/confirm':
                local=self.request.connection.stream.socket.getsockname()[0]
                self.write(await asyncio.to_thread(network.confirm,self.request.host,local));return
            if route=='network/rollback':
                await asyncio.to_thread(network.rollback,None,'管理员已恢复原配置');self.write({'ok':True});return
            if route=='npu-jobs/cancel':
                row=npu_jobs.find(data.get('id'))
                if not row or (row['owner']!=self.current_user and self.current_user!=ADMIN):raise ValueError('无权操作此任务')
                result=npu_jobs.update(row['id'],row['project'],'request_cancel')
                if row['status']=='running':
                    with scheduler.lock:p=dict(scheduler.project(row['project']))
                    req=tornado.httpclient.HTTPRequest('http://127.0.0.1:'+str(p['port'])+'/notebook/'+p['id']+'/api/kernels/'+row['kernel']+'/interrupt',method='POST',body='{}',headers={'Authorization':'token '+p['token']},request_timeout=5)
                    await tornado.httpclient.AsyncHTTPClient().fetch(req,raise_error=False)
                self.write(result);return
            parts=route.split('/')
            if len(parts)!=3 or parts[0]!='project':raise ValueError('未知接口')
            ident=await asyncio.to_thread(scheduler.request,parts[1],parts[2],data,self.current_user)
            self.write(dict(ok=True,**ident) if isinstance(ident,dict) else {'ok':True,'id':ident})
        except (ValueError,RuntimeError,KeyError) as e:raise tornado.web.HTTPError(400,reason=str(e))

class Launch(Base):
    def get(self,ident):
        try:scheduler.authorized_project(ident,self.current_user)
        except ValueError:raise tornado.web.HTTPError(404)
        self.render('waiting.html',ident=ident)

class Experiment(Base):
    def get(self,ident):
        try:
            p=scheduler.authorized_project(ident,self.current_user)
            if p['id']!=ident:raise ValueError('请打开自己的实验实例')
        except ValueError:raise tornado.web.HTTPError(404)
        _=self.xsrf_token
        self.render('experiment.html',ident=ident)

class Certificate(Base):
    def get(self):
        self.set_header('Content-Type','application/x-pem-file');self.set_header('Content-Disposition','attachment; filename=edge-lab-certificate.pem')
        self.write((BASE/'tls'/'certificate.pem').read_bytes())

class NotebookProxy(tornado.websocket.WebSocketHandler):
    def get_current_user(self):
        value=self.get_secure_cookie('edge_session',max_age_days=.5)
        user=value.decode() if value else None
        return user if user and accounts.exists(user) else None
    def set_default_headers(self):self.set_header('X-Content-Type-Options','nosniff')
    def prepare(self):
        if not self.current_user:raise tornado.web.HTTPError(401)
    def check_xsrf_cookie(self):
        # JSON/API writes are independently guarded. Notebook writes use its own token,
        # injected only after same-origin session and CSRF validation here.
        # Jupyter owns its own _xsrf cookie. Do not compare it to the portal's
        # independent edge_xsrf cookie; require browser-controlled same-origin headers.
        origin=self.request.headers.get('Origin')
        referer=self.request.headers.get('Referer')
        value=origin or referer
        if not value or urllib.parse.urlsplit(value).netloc!=self.request.host:raise tornado.web.HTTPError(403,reason='无效的请求来源')
    def project(self,ident):
        try:p=scheduler.authorized_project(ident,self.current_user)
        except ValueError:raise tornado.web.HTTPError(404)
        if p['status']!='running':raise tornado.web.HTTPError(409,reason='实验环境未运行')
        return p
    def check_origin(self,origin):return urllib.parse.urlsplit(origin).netloc==self.request.host
    def select_subprotocol(self,protocols):return 'v1.kernel.websocket.jupyter.org' if 'v1.kernel.websocket.jupyter.org' in protocols else None
    async def get(self,ident,tail):
        self.project(ident)
        if self.request.headers.get('Upgrade','').lower()=='websocket':return await super().get(ident,tail)
        return await self.proxy(ident,tail)
    async def post(self,ident,tail):await self.proxy(ident,tail)
    async def put(self,ident,tail):await self.proxy(ident,tail)
    async def patch(self,ident,tail):await self.proxy(ident,tail)
    async def delete(self,ident,tail):await self.proxy(ident,tail)
    async def head(self,ident,tail):await self.proxy(ident,tail)
    async def proxy(self,ident,tail):
        p=self.project(ident)
        headers=self.request.headers.copy()
        for k in ['Cookie','Content-Length','Connection','Accept-Encoding','Authorization']:headers.pop(k,None)
        headers['Authorization']='token '+p['token'];headers['X-Forwarded-Proto']='https'
        url='http://127.0.0.1:'+str(p['port'])+self.request.uri
        body=self.request.body if self.request.method not in ('GET','HEAD') else None
        req=tornado.httpclient.HTTPRequest(url,method=self.request.method,headers=headers,body=body,follow_redirects=False,request_timeout=120,allow_nonstandard_methods=True,decompress_response=False)
        response=await tornado.httpclient.AsyncHTTPClient().fetch(req,raise_error=False)
        if 200<=response.code<300:
            try:
                path=None;select=True
                if self.request.method=='PUT' and tail.startswith('lab/api/workspaces/'):
                    path=scheduler.workspace_document(self.json_payload(self.request.body))
                elif self.request.method in ('POST','PUT','PATCH') and tail.startswith(('api/contents','api/sessions')):
                    model=self.json_payload(response.body)
                    path=model.get('path')
                    select=self.request.method in ('POST','PATCH')
                elif self.request.method=='GET' and tail.startswith('lab/tree/'):
                    path=urllib.parse.unquote(tail[len('lab/tree/'):])
                if path:await asyncio.to_thread(scheduler.remember_document,ident,path,self.current_user,select)
            except (ValueError,TypeError,KeyError,OSError):
                logging.warning('Could not record Notebook resume path for project %s',ident)
        self.set_status(response.code)
        for k,v in response.headers.get_all():
            if k.lower() not in ('content-length','transfer-encoding','connection','set-cookie','server'):
                if k.lower()=='location':v=v.replace('http://127.0.0.1:'+str(p['port']),'')
                self.set_header(k,v)
        for cookie in response.headers.get_list('Set-Cookie'):self.add_header('Set-Cookie',cookie)
        body=response.body or b''
        if self.request.method=='GET' and 'text/html' in response.headers.get('Content-Type','') and tail.startswith('lab'):
            import re
            html=body.decode('utf-8')
            def expose(match):
                data=json.loads(match.group(2));data['exposeAppInBrowser']=True
                return match.group(1)+json.dumps(data).replace('<','\\u003c')+match.group(3)
            html=re.sub(r'(<script[^>]*id=[\"\']jupyter-config-data[\"\'][^>]*>)(.*?)(</script>)',expose,html,flags=re.S)
            body=html.encode('utf-8')
        if self.request.method=='HEAD' or response.code in (204,304):self.finish()
        else:self.finish(body)
    @staticmethod
    def json_payload(body):
        if not body or len(body)>4*1024**2:return {}
        value=json.loads(body)
        return value if isinstance(value,dict) else {}
    async def open(self,ident,tail):
        self.backend=None;p=self.project(ident)
        protocol=self.selected_subprotocol
        headers={'Authorization':'token '+p['token'],'Host':self.request.host,'Origin':'https://'+self.request.host}
        try:
            self.backend=await tornado.websocket.websocket_connect(tornado.httpclient.HTTPRequest('ws://127.0.0.1:'+str(p['port'])+self.request.uri,headers=headers),subprotocols=[protocol] if protocol else None,max_message_size=64*1024**2)
            tornado.ioloop.IOLoop.current().spawn_callback(self.read_backend)
        except (tornado.websocket.WebSocketClosedError,tornado.httpclient.HTTPClientError):self.close()
    async def read_backend(self):
        try:
            while True:
                message=await self.backend.read_message()
                if message is None:break
                await self.write_message(message,binary=isinstance(message,bytes))
        except (tornado.websocket.WebSocketClosedError,tornado.httpclient.HTTPClientError):pass
        finally:self.close()
    async def on_message(self,message):
        if getattr(self,'backend',None):await self.backend.write_message(message,binary=isinstance(message,bytes))
    def on_close(self):
        if getattr(self,'backend',None):self.backend.close()

def main():
    network.recover_pending()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    for target in (monitor.loop,scheduler.loop,npu_job_loop):threading.Thread(target=target,daemon=True).start()
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(BASE/'tls'/'certificate.pem'),str(BASE/'tls'/'private-key.pem'))
    application=tornado.web.Application([(r'/login',Login),(r'/logout',Logout),(r'/',Home),(r'/device',DevicePage),(r'/wifi',WifiPage),(r'/assets/(device.js|wifi.js|device.css|version-info.js)',tornado.web.StaticFileHandler,{'path':str(HERE)}),(r'/alarms(?:/([a-f0-9]{16}))?/?',AlarmPage),(r'/certificate.pem',Certificate),(r'/api/(.*)',API),(r'/launch/([a-f0-9]{16})',Launch),(r'/experiment/([a-f0-9]{16})',Experiment),(r'/notebook/([a-f0-9]{16})/(.*)',NotebookProxy)],template_path=str(HERE),compiled_template_cache=False,cookie_secret=secret('cookie-secret'),xsrf_cookies=True,xsrf_cookie_name='edge_xsrf',xsrf_cookie_kwargs=dict(secure=True,samesite='Lax'),websocket_max_message_size=64*1024**2,debug=False)
    application.add_handlers(r'.*',[(r'/internal/npu-jobs',internal_handler(scheduler,npu_jobs))])
    from teacher_progress import install as install_teacher_progress
    install_teacher_progress(application)
    server=tornado.httpserver.HTTPServer(application,ssl_options=ctx,max_body_size=128*1024**2)
    server.listen(int(os.environ.get('EDGE_LAB_PORT','443')),address='0.0.0.0')
    logging.info('Edge Lab HTTPS portal started')
    tornado.ioloop.IOLoop.current().start()

if __name__=='__main__':main()
