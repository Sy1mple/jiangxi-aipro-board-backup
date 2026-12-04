"""Broker endpoints: kernel token authentication and ordinary account visibility."""
import asyncio,hmac,json,re,urllib.request,urllib.error,subprocess
import tornado.web

def kernel_alive(scheduler,project,kernel,worker_pid=None):
    try:
        with scheduler.lock:p=dict(scheduler.project(project))
    except ValueError:return False
    if p['status']!='running':return False
    if worker_pid is not None:
        try:
            result=subprocess.run(['docker','exec','edge-lab-'+project,'/bin/kill','-0',str(int(worker_pid))],capture_output=True,timeout=4)
            return result.returncode==0
        except (OSError,ValueError,subprocess.TimeoutExpired):return None
    request=urllib.request.Request('http://127.0.0.1:'+str(p['port'])+'/notebook/'+project+'/api/kernels/'+kernel,headers={'Authorization':'token '+p['token']})
    try:
        with urllib.request.urlopen(request,timeout=3) as response:return response.status==200
    except urllib.error.HTTPError as error:
        return False if error.code==404 else None
    except (OSError,TimeoutError):return None

def internal_handler(scheduler,broker):
    class Internal(tornado.web.RequestHandler):
        def check_xsrf_cookie(self):pass  # Dedicated secret-token endpoint; never accepts browser cookies.
        async def post(self):
            try:
                data=json.loads(self.request.body);project=data.get('project','')
                if not re.fullmatch('[a-f0-9]{16}',project):raise ValueError('无效的实验')
                with scheduler.lock:p=dict(scheduler.project(project))
                supplied=self.request.headers.get('Authorization','')
                if not hmac.compare_digest(supplied,'Bearer '+p['token']):raise tornado.web.HTTPError(403)
                action=data.get('action')
                if action in ['submit','register']:
                    if not p['npu'] or p['status']!='running':raise ValueError('NPU 实验未运行')
                    kernel=data.get('kernel','');key=data.get('key','')
                    if not re.fullmatch('[a-f0-9-]{16,64}',kernel):raise ValueError('无效的内核标识')
                    pid=data.get('worker_pid')
                    if type(pid) is not int or not 1<=pid<=2**22:raise ValueError('无效的任务进程')
                    if action=='register':result=broker.register(p['owner'],project,kernel,pid)
                    else:
                        if not re.fullmatch('[a-f0-9]{32}',key):raise ValueError('无效的任务标识')
                        if await asyncio.to_thread(kernel_alive,scheduler,project,kernel) is not True:raise ValueError('任务内核不存在')
                        result=broker.submit(p['owner'],project,kernel,key,data.get('label','NPU 运算'),worker_pid=pid)
                else:result=broker.update(data.get('id'),project,action)
                self.write(result)
            except (KeyError,TypeError,ValueError) as error:raise tornado.web.HTTPError(400,reason=str(error))
    return Internal
