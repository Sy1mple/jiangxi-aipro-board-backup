"""IPython NPU admission hooks; preserve ordinary CPU cells and live variables."""
import atexit,builtins,contextlib,functools,json,os,pathlib,secrets,ssl,sys,threading,time,urllib.request,urllib.error

class Lease:
    def __init__(self):
        self.project=os.environ['EDGE_PROJECT_ID'];self.job=None;self.last_poll=0;self.response={};self.local=threading.local();self.backends=set();self.operation_lock=threading.RLock()
        cfg=json.loads(pathlib.Path('/tmp/edge-jupyter.json').read_text())
        self.token=cfg['IdentityProvider']['token']
        self.kernel=os.environ.get('EDGE_NPU_KERNEL') or pathlib.Path(__import__('ipykernel').get_connection_file()).stem.removeprefix('kernel-')
        os.environ['EDGE_NPU_KERNEL']=self.kernel
        self.url=os.environ.get('EDGE_NPU_BROKER_URL','https://172.17.0.1/internal/npu-jobs')
        self.call(dict(action='register',kernel=self.kernel,worker_pid=os.getpid()))
        self.closed=False;self.guard=threading.RLock();self.worker=threading.Thread(target=self.heartbeat,daemon=True);self.worker.start()
        atexit.register(self.finish)
    def call(self,data):
        deadline=time.monotonic()+90
        attempt=0
        while True:
            try:
                from edge_runtime_transport import post_json
                return post_json(self.url,dict(data,project=self.project),self.token)
            except urllib.error.HTTPError as error:
                if error.code not in [502,503,504] or time.monotonic()>=deadline:raise
            except OSError:
                if time.monotonic()>=deadline:raise
            attempt+=1
            time.sleep(min(3,.5*attempt))
    def heartbeat(self):
        while not self.closed:
            time.sleep(5)
            with self.guard:job=self.job
            if job:
                try:
                    response=self.call(dict(action='heartbeat',id=job))
                    with self.guard:
                        if self.job==job:self.response=response
                except Exception:pass  # Server retains live-kernel leases across network failures.
    def acquire(self,label='NPU 运算',backend=None):
        with self.operation_lock:return self._enter(label,backend)
    def _enter(self,label,backend=None):
        if getattr(self.local,'inside',False):return
        if backend:self.backends.add(backend)
        self.local.inside=True
        try:
            if self.job:
                if time.monotonic()-self.last_poll>1:
                    self.response=self.call(dict(action='heartbeat',id=self.job));self.last_poll=time.monotonic()
                if self.response.get('status')!='running':raise RuntimeError('NPU 任务已取消，请重新运行此单元')
                if self.response.get('cancel_requested'):raise KeyboardInterrupt('NPU 任务已由用户取消')
                if self.response.get('yield_requested'):
                    self.sync();self.release();return self._acquire(label)
                return
            return self._acquire(label)
        finally:self.local.inside=False
    def _acquire(self,label):
        response=self.call(dict(action='submit',kernel=self.kernel,worker_pid=os.getpid(),key=secrets.token_hex(16),label=label))
        with self.guard:self.job=response['id']
        printed=False
        try:
            while response['status']=='queued':
                if not printed:print('NPU 任务排队中：'+response.get('reason','等待执行名额')+'；Notebook 可继续编辑，获得名额后自动执行。',flush=True);printed=True
                time.sleep(.5);response=self.call(dict(action='heartbeat',id=self.job))
            if response['status']!='running':raise RuntimeError('NPU 任务已取消')
            self.response=response;self.last_poll=time.monotonic()
            if printed:print('已获得 NPU 执行名额。',flush=True)
        except BaseException:
            self.release(cancel=True);raise
    def release(self,cancel=False):
        with self.guard:job=self.job
        if not job:return
        try:self.call(dict(action='cancel' if cancel else 'release',id=job))
        except Exception:
            # A failed release must not be reported as successful. Reconciliation
            # keeps the slot reserved until a later release or confirmed exit.
            return
        with self.guard:self.job=None
        self.response={}
    def sync(self):
        torch=sys.modules.get('torch')
        if torch is not None and hasattr(torch,'npu') and torch.npu.is_initialized():torch.npu.synchronize()
        ms=sys.modules.get('mindspore')
        if 'mindspore' in self.backends and ms is not None and hasattr(ms,'hal') and hasattr(ms.hal,'synchronize'):ms.hal.synchronize()
        acl=sys.modules.get('acl')
        if 'acl' in self.backends and acl is not None and hasattr(acl,'rt'):
            result=acl.rt.synchronize_device()
            if result not in (None,0):raise RuntimeError('AscendCL 同步失败，暂不归还执行名额: '+str(result))
    def finish(self,*args):
        if not self.job:return
        self.local.inside=True
        try:
            self.sync()
            torch=sys.modules.get('torch')
            if torch is not None and hasattr(torch,'npu') and torch.npu.is_initialized():torch.npu.empty_cache()
            self.release()
        finally:self.local.inside=False

_worker_shell=None
def install(ip):
    global _worker_shell
    if ip is None:
        if _worker_shell is None:
            class Events:
                def register(self,*args):pass
            class Shell:events=Events()
            _worker_shell=Shell()
        ip=_worker_shell
    if getattr(ip,'_edge_npu_lease',None):return ip._edge_npu_lease
    if not os.environ.get('EDGE_PROJECT_ID') or not pathlib.Path('/dev/davinci0').exists():return None
    lease=Lease();ip._edge_npu_lease=lease;mode=None;wrapping=False
    def wrap(obj,name,predicate=None,backend=None):
        original=getattr(obj,name,None)
        if not callable(original) or getattr(original,'_edge_npu_gate',False):return
        @functools.wraps(original)
        def gated(*args,**kwargs):
            if predicate is None or predicate(*args,**kwargs):lease.acquire(name,backend)
            return original(*args,**kwargs)
        gated._edge_npu_gate=True;setattr(obj,name,gated)
    def patch_loaded():
        nonlocal mode,wrapping
        if wrapping:return
        wrapping=True
        try:
            torch=sys.modules.get('torch')
            if torch is not None and hasattr(torch,'Tensor') and not getattr(getattr(torch,'__spec__',None),'_initializing',False):
                if mode is None:
                    from torch.overrides import TorchFunctionMode
                    def npu(value):
                        if isinstance(value,torch.Tensor):return value.device.type in ['npu','privateuseone']
                        if isinstance(value,torch.device):return value.type in ['npu','privateuseone']
                        if isinstance(value,str):return value.startswith(('npu','privateuseone'))
                        if isinstance(value,(tuple,list)):return any(npu(v) for v in value)
                        if isinstance(value,dict):return any(npu(v) for v in value.values())
                        return False
                    class Mode(TorchFunctionMode):
                        def __torch_function__(self,func,types,args=(),kwargs=None):
                            # Device objects, tensor shape/dtype/device and size
                            # queries are host metadata, not NPU submissions.
                            metadata=func is torch.device or getattr(func,'__name__','') in ['device','__get__','size','stride','dim','ndimension','numel','nelement','is_contiguous']
                            if not metadata and (npu(args) or npu(kwargs or {})):lease.acquire(str(func),'torch')
                            return func(*args,**(kwargs or {}))
                    mode=Mode();mode.__enter__()
                if hasattr(torch,'npu'):
                    for name in ['set_device','init','_lazy_init']:wrap(torch.npu,name,backend='torch')
            acl=sys.modules.get('acl')
            if acl is not None:
                for obj,names in [(getattr(acl,'rt',None),['set_device','create_context','malloc','malloc_cached','memcpy','memcpy_async']), (getattr(acl,'mdl',None),['execute','execute_async','load_from_file','load_from_mem'])]:
                    if obj is not None:
                        for name in names:wrap(obj,name,backend='acl')
                if hasattr(acl,'op'):
                    for name in ['execute','compile_and_execute','cast','compile']:wrap(acl.op,name,backend='acl')
                def closing(obj,name):
                    original=getattr(obj,name,None)
                    if not callable(original) or getattr(original,'_edge_npu_gate',False):return
                    @functools.wraps(original)
                    def close(*args,**kwargs):
                        if 'acl' in lease.backends and lease.job:
                            result=acl.rt.synchronize_device()
                            if result not in (None,0):raise RuntimeError('AscendCL 关闭前同步失败: '+str(result))
                        result=original(*args,**kwargs)
                        if result in (None,0):lease.backends.discard('acl')
                        return result
                    close._edge_npu_gate=True;setattr(obj,name,close)
                closing(acl,'finalize')
                if hasattr(acl,'rt'):
                    closing(acl.rt,'reset_device');closing(acl.rt,'destroy_context')
            ms=sys.modules.get('mindspore')
            if ms is not None and hasattr(ms,'get_context'):
                def ascend(*a,**kw):
                    try:return str(ms.get_context('device_target')).lower()=='ascend'
                    except Exception:return False
                def setting_ascend(*a,**kw):return str(kw.get('device_target','')).lower()=='ascend' or ascend()
                wrap(ms,'set_context',setting_ascend,backend='mindspore')
                if hasattr(ms,'nn') and hasattr(ms.nn,'Cell'):wrap(ms.nn.Cell,'__call__',ascend,backend='mindspore')
                if hasattr(ms,'ops') and hasattr(ms.ops,'Primitive'):wrap(ms.ops.Primitive,'__call__',ascend,backend='mindspore')
                api=sys.modules.get('mindspore.common.api')
                if api is not None:
                    for name in ['_MindsporeFunctionExecutor','_CellGraphExecutor']:
                        executor=getattr(api,name,None)
                        if executor is not None:
                            for operation in ['__call__','run','compile']:wrap(executor,operation,ascend,backend='mindspore')
                if hasattr(ms,'Model'):
                    for name in ['train','predict','eval']:wrap(ms.Model,name,ascend,backend='mindspore')
        finally:wrapping=False
    original_import=builtins.__import__
    def importing(name,*args,**kwargs):
        result=original_import(name,*args,**kwargs)
        if not wrapping and name.split('.')[0] in ['torch','torch_npu','acl','mindspore']:patch_loaded()
        return result
    builtins.__import__=importing
    def pre(info):patch_loaded()
    def post(result):lease.finish()
    ip.events.register('pre_run_cell',pre);ip.events.register('post_run_cell',post)
    patch_loaded()
    return lease

def load_ipython_extension(ip):install(ip)

@contextlib.contextmanager
def npu_task(label='NPU 任务'):
    """Explicit boundary for custom extensions/worker code not using the hooks."""
    from IPython import get_ipython
    lease=install(get_ipython());lease.acquire(label)
    try:yield
    finally:lease.finish()
