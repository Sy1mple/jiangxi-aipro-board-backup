"""Attach hooks to idle legacy kernels without interrupting a running cell."""
import asyncio,json,secrets,urllib.request
import tornado.httpclient,tornado.websocket

async def attach(port,project,token,kernel,code=None):
    url='ws://127.0.0.1:'+str(port)+'/notebook/'+project+'/api/kernels/'+kernel+'/channels'
    req=tornado.httpclient.HTTPRequest(url,headers={'Authorization':'token '+token,'Origin':'http://127.0.0.1:'+str(port)},connect_timeout=3,request_timeout=5)
    socket=await tornado.websocket.websocket_connect(req,connect_timeout=5)
    ident=secrets.token_hex(16)
    code=code or "from edge_npu_runtime import load_ipython_extension; load_ipython_extension(get_ipython())"
    await socket.write_message(json.dumps(dict(header=dict(msg_id=ident,msg_type='execute_request',username='platform',session=secrets.token_hex(16),version='5.3'),parent_header={},metadata={},content=dict(code=code,silent=True,store_history=False,user_expressions={},allow_stdin=False,stop_on_error=True),channel='shell',buffers=[])))
    try:
        for _ in range(40):
            raw=await asyncio.wait_for(socket.read_message(),timeout=8)
            if raw is None:return False
            if isinstance(raw,bytes):continue
            message=json.loads(raw)
            if message.get('parent_header',{}).get('msg_id')!=ident:continue
            if message.get('header',{}).get('msg_type')=='execute_reply':return message['content']['status']=='ok'
    finally:socket.close()
    return False

def bootstrap_idle(scheduler,broker):
    with scheduler.lock:projects=[dict(p) for p in scheduler.state['projects'] if p.get('npu') and p['status']=='running']
    registered={(r['project'],r['kernel']) for r in broker.snapshot()['managed_kernels']}
    for project in projects:
        request=urllib.request.Request('http://127.0.0.1:'+str(project['port'])+'/notebook/'+project['id']+'/api/kernels',headers={'Authorization':'token '+project['token']})
        try:
            with urllib.request.urlopen(request,timeout=3) as response:kernels=json.load(response)
            for kernel in kernels:
                if kernel.get('execution_state')!='idle' or (project['id'],kernel['id']) in registered:continue
                asyncio.run(attach(project['port'],project['id'],project['token'],kernel['id']))
        except (OSError,ValueError,TimeoutError,asyncio.TimeoutError):continue
