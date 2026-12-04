import hashlib, copy, json, os, pathlib, re, secrets, shutil, socket, threading, time, urllib.request, urllib.error
from monitor import GIB, run, meminfo
from durability import atomic_bytes,atomic_json,load_json,flush_filesystem,fsync_directory,read_document,restore_document
from experiment_catalog import ensure_catalog, prepare_kernel
from lesson_layout import prepare_workspace_layout
from npu_sharing import ensure_shared
from training_checkpoint import request_training_checkpoints,retire_training_sessions

EXPERIMENT_PORTS=(20000,29999)  # 实验容器专用端口段，避开系统临时端口段
def port_free(port):
    try:
        with socket.socket() as s:
            s.bind(('127.0.0.1',int(port)));return True
    except OSError:return False
BASE = pathlib.Path(os.environ.get('EDGE_LAB_DATA','/data/edge-lab-platform'))
IDENT = re.compile(r'^[a-f0-9]{16}$')
LAB_APP_DIR='/usr/local/miniconda3/share/jupyter/lab'

def npu_resource_reason(device,requested_gb):
    """Check compute pressure only; CPU and NPU use the same system memory.

    npu-smi's DDR used/free includes reclaimable system page cache on 310B.
    Memory admission is already checked in tick using MemAvailable, outstanding
    container reservations and a host margin. Do not charge the quota twice.
    """
    usage=device.get('npu_percent');duration=device.get('npu_busy_seconds',0)
    if isinstance(usage,(int,float)) and usage>=95 and isinstance(duration,(int,float)) and duration>=12:
        return 'NPU 持续高负载，等待计算资源释放'
    return ''

def lab_script_url(html,base_url):
    if 'application assets not found' in html.lower() or 'jupyterlab error' in html.lower():
        raise ValueError('JupyterLab 前端资源未加载，实验尚未就绪')
    scripts=re.findall(r'<script\b[^>]*\bsrc=[\"\x27]([^\"\x27]+)',html,re.I)
    for src in scripts:
        if src.startswith(base_url) and '/static/' in src and urllib.parse.urlsplit(src).path.endswith('.js'):
            return src
    raise ValueError('JupyterLab 页面未包含可用的前端脚本')

def notebook(title, npu=False):
    code = "print('实验环境已就绪')\nimport sys\nprint(sys.version)"
    if npu:
        code = "import acl\nprint('AscendCL 版本:', acl.get_version())\nr = acl.init()\nprint('初始化:', r)\ntry:\n    if r == 0:\n        print('设备数量:', acl.rt.get_device_count())\nfinally:\n    if r == 0:\n        print('释放:', acl.finalize())"
    return dict(cells=[dict(cell_type='markdown',metadata={},source=[f'# {title}\n','修改下方代码开始实验。文件保存在本项目中；结束实验后可再次打开。']),dict(cell_type='code',execution_count=None,metadata={},outputs=[],source=[code])],metadata=dict(kernelspec=dict(display_name='Python 3.9',language='python',name='python3'),language_info=dict(name='python',version='3.9')),nbformat=4,nbformat_minor=5)

class Scheduler:
    def __init__(self, monitor):
        self.monitor=monitor; self.lock=threading.RLock()
        if BASE.as_posix().startswith('/data/') and not os.path.ismount('/data'):raise RuntimeError('数据盘未挂载，拒绝创建空白实验记录')
        BASE.mkdir(parents=True,exist_ok=True); (BASE/'projects').mkdir(exist_ok=True)
        self.file=BASE/'state.json'
        self.state=load_json(self.file,{'projects':[], 'events':[], 'runs':[]},lambda d:isinstance(d,dict) and all(isinstance(d.get(k),list) for k in ['projects','events','runs']))
        self.pool_max=max(1,int((meminfo()['MemTotal']-2*GIB)//GIB))
        self.pool=min(self.pool_max,self.state.get('pool_gb',max(1,int((meminfo()['MemTotal']-4*GIB)//GIB))))
        self.reconcile()
        if not self.state['projects']:
            self.create('Python 开发与数据分析','基础实训',False,2,is_template=True)
            self.create('AscendCL 基础实验','AI 加速实训',True,2,is_template=True)
        ensure_catalog(self)

    def save(self):
        atomic_json(self.file,self.state,backup=True)

    def event(self, text, project=None):
        self.state['events'].append(dict(time=time.time(),text=text,project=project))
        self.state['events']=self.state['events'][-500:]

    def project(self, ident):
        if not IDENT.fullmatch(ident): raise ValueError('无效的项目编号')
        for p in self.state['projects']:
            if p['id']==ident: return p
        raise ValueError('项目不存在')

    def root(self, p): return BASE/'projects'/p['id']
    def workspace(self,p): return self.root(p)/'workspace'
    def cname(self,p): return 'edge-lab-'+p['id']

    def inspect(self,p):
        try: return json.loads(run(['docker','inspect',self.cname(p)],5))[0]
        except Exception: return None

    def reconcile(self):
        for p in self.state['projects']:
            p.setdefault('owner','HwHiAiUser')
            # Migrate only untouched seeded projects. Existing user projects retain their scope.
            p.setdefault('is_template',p['name'] in ('Python 开发与数据分析','AscendCL 基础实验') and not p.get('last_open'))
            self.recover_progress(p)
            info=self.inspect(p)
            if info and info['State']['Running']:
                p.update(status='running',pid=info['State']['Pid'],allocated_gb=int(info['HostConfig']['Memory']//GIB))
                cfg=self.root(p)/'jupyter-config.json'
                if cfg.exists():p['port']=json.loads(cfg.read_text())['ServerApp']['port']
            else:
                if p.get('status') in ('running','starting','stopping'):
                    self.event('上次运行意外中断，已保存的实验进度可继续使用',p['id'])
                    for r in self.state['runs']:
                        if r['project']==p['id'] and not r.get('ended'):r.update(ended=time.time(),result='interrupted')
                p.update(status='stopped',allocated_gb=0,pid=0,reason='')
        self.save()

    def create(self,name,group,npu,gb,owner='HwHiAiUser',is_template=False,source_template=None,template_path=None,resource_pack=None):
        with self.lock:
            if resource_pack not in (None,'multimodal-v1'):raise ValueError('未知的共享课程资源')
            name=str(name).strip(); group=str(group).strip() or '自主实验项目'
            if not name or len(name)>80 or len(group)>80: raise ValueError('项目和分组名称请控制在 1–80 字')
            if len(self.state['projects'])>=500: raise ValueError('最多保存 500 个项目')
            gb=self.valid_gb(gb)
            p=dict(id=secrets.token_hex(8),name=name,group=group,npu=bool(npu),requested_gb=gb,allocated_gb=0,status='stopped',reason='',created=time.time(),last_open=None,last_saved=None,token=secrets.token_urlsafe(32),port=0,pid=0,elastic=True,max_gb=min(self.pool,max(gb,6)),last_resize=0,owner=owner,is_template=is_template,source_template=source_template)
            if resource_pack:p['resource_pack']=resource_pack
            root=self.root(p); root.mkdir(); (root/'history').mkdir(); (root/'template').mkdir()
            (root/'template'/'main.ipynb').write_text(json.dumps(notebook(name,npu),ensure_ascii=False,indent=2),encoding='utf-8')
            if template_path is not None:shutil.copytree(template_path,root/'template',dirs_exist_ok=True)
            shutil.copytree(root/'template',self.workspace(p)); self.own(self.workspace(p))
            flush_filesystem(root)
            self.state['projects'].append(p); self.event('创建实验项目：'+name,p['id']); self.save(); return p['id']

    def authorized_project(self,ident,user,create=False):
        with self.lock:
            p=self.project(ident)
            if p.get('is_template'):
                existing=next((x for x in self.state['projects'] if x.get('source_template')==ident and x.get('owner')==user),None)
                if existing:return existing
                if not create:raise ValueError('请先启动自己的实验实例')
                new_id=self.create(p['name'],p['group'],p['npu'],p['requested_gb'],owner=user,source_template=ident,template_path=self.root(p)/'template',resource_pack=p.get('resource_pack'))
                instance=self.project(new_id)
                if p.get("experiment_info"):instance["experiment_info"]=copy.deepcopy(p["experiment_info"])
                self.save()
                return instance
            if p.get('owner')!=user:raise ValueError('无权访问其他用户的实验实例')
            return p

    def save_progress(self,ident,document,user):
        # Never hold the scheduler lock while a training kernel reaches its safe
        # checkpoint boundary: that kernel still needs NPU heartbeat requests.
        with self.lock:
            checkpoint_project=self.authorized_project(ident,user)
            checkpoint_workspace=self.workspace(checkpoint_project)
        training_saved=request_training_checkpoints(checkpoint_workspace)
        with self.lock:
            p=self.authorized_project(ident,user)
            if p['status'] in ('starting','stopping'):raise ValueError('实验环境状态变化中，请稍后保存')
            if document and not self.valid_document(p,document):raise ValueError('保存文档不存在或路径无效')
            document=document or self.resume_document(p)
            if not document:raise ValueError('没有可保存的实验文档')
            raw=read_document(self.workspace(p),document)
            if document.endswith('.ipynb'):
                nb=json.loads(raw)
                if not isinstance(nb.get('cells'),list):raise ValueError('Notebook 文件无效')
            snapshots=self.root(p)/'saved-documents';snapshots.mkdir(exist_ok=True)
            filename=secrets.token_hex(16)+'.data'
            atomic_bytes(snapshots/filename,raw)
            # Notebook writes have completed in Jupyter before this API call.
            # Flush all project files/data as well, not only the selected document.
            flush_filesystem(self.workspace(p))
            saved_at=time.time()
            progress=dict(version=1,project=p['id'],owner=p['owner'],document=document,
                          saved_at=saved_at,snapshot=filename,sha256=hashlib.sha256(raw).hexdigest())
            atomic_json(self.root(p)/'progress.json',progress,backup=True)
            p.update(saved_at=saved_at,last_document=document)
            for r in reversed(self.state['runs']):
                if r['project']==p['id'] and not r.get('ended'):r['last_saved']=saved_at;break
            self.event('实验进度已保存并确认落盘',p['id']);self.save()
            return dict(id=p['id'],saved_at=saved_at,document=document,durable=True,training_checkpoints=training_saved)

    def clear_progress(self,p):
        for name in ['progress.json','progress.json.bak']:
            path=self.root(p)/name
            if path.exists():path.unlink()
        p.pop('saved_at',None)
        fsync_directory(self.root(p))

    def recover_progress(self,p):
        root=self.root(p);workspace=self.workspace(p)
        # Recover an interrupted restore without creating an empty workspace.
        if not workspace.exists():
            backups=sorted((root/'history').glob('restore-*'),key=lambda f:f.name)
            if backups:backups[-1].rename(workspace);fsync_directory(root)
            else:raise RuntimeError('实验工作区缺失，请恢复备份：'+p['id'])
        progress=load_json(root/'progress.json',{})
        if not progress:return
        if progress.get('project')!=p['id'] or progress.get('owner')!=p['owner']:raise RuntimeError('实验保存记录归属不匹配')
        filename=progress.get('snapshot','')
        if not re.fullmatch(r'[a-f0-9]{32}\.data',filename):raise RuntimeError('实验保存快照无效')
        raw=read_document(root/'saved-documents',filename)
        if hashlib.sha256(raw).hexdigest()!=progress.get('sha256'):raise RuntimeError('实验保存快照校验失败')
        document=progress['document']
        try:
            current=read_document(workspace,document)
            if document.endswith('.ipynb') and not isinstance(json.loads(current).get('cells'),list):raise ValueError('Notebook 无效')
        except (OSError,ValueError):
            restore_document(workspace,document,raw)
            self.event('已从确认落盘的快照恢复实验文档',p['id'])
        if self.valid_document(p,document):p.update(last_document=document,saved_at=progress['saved_at'])

    def own(self,path):
        os.chown(path,1000,1000)
        if path.is_dir():
            for child in path.rglob('*'):
                if not child.is_symlink(): os.chown(child,1000,1000)

    def valid_gb(self,n):
        if type(n) is not int or not 1<=n<=self.pool: raise ValueError(f'内存必须为 1–{self.pool} 的整数，每档 1 GB')
        return n

    def used(self): return sum(p.get('allocated_gb',0) for p in self.state['projects'])

    def usage(self,p):
        if not p.get('pid'): return 0
        try:
            for line in pathlib.Path('/proc/'+str(p['pid'])+'/cgroup').read_text().splitlines():
                _,controllers,rel=line.split(':',2)
                if 'memory' in controllers.split(','):
                    path=pathlib.Path('/sys/fs/cgroup/memory'+rel)
                    return int((path/'memory.usage_in_bytes').read_text())
        except (FileNotFoundError,ProcessLookupError): pass
        return 0

    def valid_document(self,p,path):
        if not isinstance(path,str) or len(path)>1024:return None
        rel=pathlib.PurePosixPath(path)
        if rel.is_absolute() or '..' in rel.parts or '\\' in path or any(part.startswith('.') for part in rel.parts):return None
        if rel.suffix.lower() not in ('.ipynb','.py','.txt','.md','.csv','.json','.yaml','.yml','.c','.cpp','.h'):return None
        root=self.workspace(p).resolve();target=(root/path).resolve()
        try:target.relative_to(root)
        except ValueError:return None
        return str(rel) if target.is_file() else None

    def resume_document(self,p):
        explicit=self.valid_document(p,p.get('last_document'))
        if explicit:return explicit
        info=p.get('experiment_info') or {}
        fallback=self.valid_document(p,info.get('inference_entry')) if info.get('course_mode')=='offline_inference' else (self.valid_document(p,info.get('training_entry')) if info.get('training_chain_verified') else None)
        fallback=fallback or self.valid_document(p,'main.ipynb')
        folder=self.workspace(p)/'.home'/'.jupyter'/'lab'/'workspaces'
        try:folder.resolve().relative_to(self.workspace(p).resolve())
        except ValueError:return fallback
        for file in sorted(folder.glob('*.jupyterlab-workspace'),key=lambda f:f.stat().st_mtime,reverse=True):
            if file.is_symlink():continue
            try:
                path=self.workspace_document(json.loads(file.read_text()))
                valid=self.valid_document(p,path)
                if valid:return valid
            except (ValueError,OSError,TypeError):pass
        return fallback

    @staticmethod
    def workspace_document(payload):
        if not isinstance(payload,dict):return None
        data=payload.get('data',{})
        if not isinstance(data,dict):return None
        layout=data.get('layout-restorer:data',{})
        if not isinstance(layout,dict):return None
        main=layout.get('main',{})
        if not isinstance(main,dict):return None
        current=main.get('current')
        if not isinstance(current,str):return None
        value=data.get(current,{})
        path=value.get('data',{}).get('path') if isinstance(value,dict) else None
        return path or (current[len('notebook:'):] if current.startswith('notebook:') else None)

    def remember_document(self,ident,path,user,select=True):
        with self.lock:
            p=self.authorized_project(ident,user)
            valid=self.valid_document(p,path)
            if valid and (select or not self.valid_document(p,p.get('last_document'))):
                if p.get('last_document')!=valid:
                    p['last_document']=valid;self.save()
            return valid

    def snapshot(self,user='HwHiAiUser'):
        with self.lock:
            templates=[p for p in self.state['projects'] if p.get('is_template')]
            owned=[p for p in self.state['projects'] if not p.get('is_template') and p.get('owner')==user]
            visible=[next((p for p in owned if p.get('source_template')==t['id']),t) for t in templates]+[p for p in owned if not p.get('source_template')]
            projects=[]
            for p in visible:
                q={k:v for k,v in p.items() if k not in ('token','port','pid')};q['memory_used']=self.usage(p)
                document=self.resume_document(p)
                q['resume_document']=document
                q['resume_url']='/notebook/'+p['id']+'/lab'+('/tree/'+urllib.parse.quote(document,safe='/') if document else '')
                path=self.workspace(p)/(document or 'main.ipynb')
                q['last_saved']=p.get('saved_at')
                q['experiment_url']='/experiment/'+p['id']
                projects.append(q)
            ids={p['id'] for p in owned}
            events=[e for e in self.state['events'] if e.get('project') in ids or e.get('project') is None]
            runs=[r for r in self.state['runs'] if r['project'] in ids]
            return dict(projects=projects,npu_policy='shared',pool_gb=self.pool,pool_max_gb=self.pool_max,reserved_bytes=meminfo()['MemTotal']-self.pool*GIB,allocated_gb=self.used(),available_gb=self.pool-self.used(),events=copy.deepcopy(events[-60:][::-1]),runs=copy.deepcopy(runs[-100:][::-1]))

    def set_pool(self,n):
        with self.lock:
            if type(n) is not int or not 1<=n<=self.pool_max:raise ValueError(f'内存池可设置为 1–{self.pool_max} GB，至少为系统保留 2 GB')
            if n<self.used():raise ValueError('内存池不能低于当前已分配容量')
            if any(p['requested_gb']>n for p in self.state['projects']):raise ValueError('请先降低超过目标内存池的实验申请配额')
            self.pool=n;self.state['pool_gb']=n;self.event(f'实验内存池调整为 {n} GB');self.save()

    def request(self,ident,action,data,user='HwHiAiUser'):
        if action=='save':
            with self.lock:
                ident=self.authorized_project(ident,user,create=True)['id']
            return self.save_progress(ident,data.get('document'),user)
        with self.lock:
            p=self.authorized_project(ident,user,create=True);ident=p['id']
            if action=='resume_document':
                if not self.remember_document(ident,data.get('path'),user):raise ValueError('Notebook 文件不存在或路径无效')
                return ident
            if action=='fork':
                new_id=self.create(p['name']+' · 独立实例',p['group'],p['npu'],p['requested_gb'],owner=user,resource_pack=p.get('resource_pack'))
                new=self.project(new_id)
                shutil.copytree(self.root(p)/'template',self.root(new)/'template',dirs_exist_ok=True)
                shutil.copytree(self.root(p)/'template',self.workspace(new),dirs_exist_ok=True)
                if p.get('experiment_info'):new['experiment_info']=copy.deepcopy(p['experiment_info'])
                self.own(self.workspace(new));self.save();return new_id
            if action=='start':
                if p['status']=='stopping':raise ValueError('实验正在结束，请稍后再启动')
                if p['status'] not in ('running','starting'):
                    p.update(status='queued',reason='等待调度',queued_at=time.time())
                p['last_open']=time.time();self.save();return ident
            if action=='quota':
                n=self.valid_gb(data.get('gb'))
                if p['status']=='starting': raise ValueError('环境正在准备，请稍后调整')
                if p['status']=='running':
                    if self.used()-p['allocated_gb']+n>self.pool: raise ValueError('可分配内存不足，请等待其他实验释放资源')
                    self.resize(p,n)
                p['requested_gb']=n;p['max_gb']=min(self.pool,max(n,p['max_gb']));self.event(f'申请内存调整为 {n} GB',ident);self.save();return
            if action=='elastic': p['elastic']=bool(data.get('enabled'));self.save();return
        if action=='end':
            self.save_progress(ident,data.get('document'),user)
            self.stop(ident);return ident
        if action=='stop': return self.stop(ident)
        if action in ('restore','reset','clear_datasets','clear_user_data','delete'):
            if data.get('confirm')!=p['name']: raise ValueError('请填写项目名称确认操作范围')
            self.stop(ident)
            with self.lock:
                ws=self.workspace(p)
                if action=='delete':
                    root=self.root(p)
                    if root.is_symlink() or root.resolve().parent!=(BASE/'projects').resolve():raise ValueError('无效的项目目录')
                    if self.inspect(p):run(['docker','rm','-f',self.cname(p)])
                    shutil.rmtree(root)
                    self.state['projects']=[x for x in self.state['projects'] if x['id']!=ident]
                    self.state['runs']=[r for r in self.state['runs'] if r['project']!=ident]
                    self.event('已删除项目：'+p['name'],ident);self.save();return
                if action=='restore':
                    if self.inspect(p):run(['docker','rm',self.cname(p)])
                    target=self.root(p)/'history'/('restore-'+str(time.time_ns()))
                    ws.rename(target);shutil.copytree(self.root(p)/'template',ws);self.own(ws)
                    p['last_document']=None;p['last_open']=None
                    self.clear_progress(p)
                elif action=='reset':
                    # Environment-specific writable settings only, retain notebook/data files.
                    home=ws/'.home'
                    if home.is_symlink(): home.unlink()
                    elif home.exists(): shutil.rmtree(home)
                elif action=='clear_datasets':
                    target=ws/'datasets'
                    if target.is_symlink(): target.unlink()
                    elif target.exists(): shutil.rmtree(target)
                else:
                    if self.inspect(p):run(['docker','rm',self.cname(p)])
                    # This project only. Parent directories are root-owned; no user-selected paths.
                    shutil.rmtree(ws);shutil.copytree(self.root(p)/'template',ws);self.own(ws)
                    history=self.root(p)/'history';shutil.rmtree(history);history.mkdir()
                    saved=self.root(p)/'saved-documents'
                    if saved.is_symlink():saved.unlink()
                    elif saved.exists():shutil.rmtree(saved)
                    self.state['runs']=[r for r in self.state['runs'] if r['project']!=ident]
                    p['last_document']=None;p['last_open']=None
                    self.clear_progress(p)
                flush_filesystem(self.root(p))
                self.event({'restore':'已还原实验，原文件归档到实验历史','reset':'已重置实验环境，项目文件保留','clear_datasets':'已清除本实验 datasets 目录','clear_user_data':'已清除本项目用户文件及历史，恢复空白模板'}[action],ident);self.save();return
        raise ValueError('未知操作')

    def retire_owner(self,user):
        """Account deleted: remove its containers and detach its projects so a
        re-created account with the same name never inherits them. Files stay."""
        with self.lock:
            projects=[p for p in self.state['projects'] if p.get('owner')==user and not p.get('is_template')]
            if any(p['status'] in ('starting','stopping','running') for p in projects):raise ValueError('该账号仍有实验在运行，请稍后重试')
            archived='deleted:'+user+':'+str(int(time.time()))
            for p in projects:
                if p['status']=='queued':p.update(status='stopped',reason='')
                if self.inspect(p):run(['docker','rm','-f',self.cname(p)])
                p['owner']=archived
                progress=load_json(self.root(p)/'progress.json',{})
                if progress:
                    progress['owner']=archived;atomic_json(self.root(p)/'progress.json',progress,backup=True)
            self.event('已删除账号 '+user+'，其 '+str(len(projects))+' 个实验已归档');self.save()

    def resize(self,p,n):
        usage=self.usage(p)
        if n<p['allocated_gb'] and usage+128*1024**2>=n*GIB:
            raise ValueError('当前占用过高，目标配额需保留至少 128 MiB 余量；请先释放变量或结束实验')
        run(['docker','update','--memory',str(n*GIB),'--memory-swap',str(n*GIB),self.cname(p)])
        info=self.inspect(p)
        if not info or info['HostConfig']['Memory']!=n*GIB: raise RuntimeError('内存配额更新未生效')
        p['allocated_gb']=n;p['last_resize']=time.time()

    def stop(self,ident):
        with self.lock:
            p=self.project(ident)
            if p['status'] in ('starting','stopping'):raise ValueError('环境正在启动或结束，请稍后重试')
            previous=p['status'];name=self.cname(p)
            p['status']='stopping';self.save()
        try:
            info=self.inspect(p)
            if info and info['State']['Running']:run(['docker','stop','--time','15',name],25)
            flush_filesystem(self.workspace(p))
        except Exception:
            with self.lock:p['status']=previous;self.save()
            raise
        with self.lock:
            p.update(status='stopped',allocated_gb=0,pid=0,reason='')
            self.finish_run(p,'ended');self.event('结束实验，资源已归还，项目文件保留',ident);self.save()

    def finish_run(self,p,result):
        for r in reversed(self.state['runs']):
            if r['project']==p['id'] and not r.get('ended'):
                r['ended']=time.time();r['result']=result
                source=self.workspace(p)
                target=self.root(p)/'history'/r['id'];target.mkdir(exist_ok=True)
                for f in source.glob('*.ipynb'):
                    if not f.is_symlink(): shutil.copy2(f,target/f.name)
                break

    def docker_args(self,p):
        args=['docker','create','--name',self.cname(p),'--label','edge.lab.managed=true','--network','bridge','--publish','127.0.0.1:'+str(p['port'])+':'+str(p['port']),'--read-only','--user','1000:1000','--group-add','1101','--group-add','1102','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','256','--memory',str(p['allocated_gb']*GIB),'--memory-swap',str(p['allocated_gb']*GIB),'--tmpfs','/tmp:rw,exec,size=512m,mode=1777','--workdir','/workspace']
        for path in ['/usr','/bin','/sbin','/lib','/lib64','/data/envs/py39','/home/HwHiAiUser/.local/lib/python3.9/site-packages','/var/davinci','/var/slogd','/var/dmp_daemon','/etc/fonts','/etc/alternatives','/etc/passwd','/etc/group','/etc/ld.so.cache','/etc/ascend_install.info','/etc/ascend_driver_install.info','/etc/sys_version.conf','/etc/hdcBasic.cfg']:
            if os.path.exists(path): args+=['--mount','type=bind,src='+path+',dst='+path+',readonly']
        args+=['--mount','type=bind,src='+str(self.workspace(p))+',dst=/workspace']
        if p.get('resource_pack'):
            if p['resource_pack']!='multimodal-v1':raise ValueError('未知的共享课程资源')
            resources='/data/edge-lab-resources/multimodal-v1'
            if not os.path.isfile(resources+'/provenance.json'):raise ValueError('共享课程资源未准备好')
            args+=['--mount','type=bind,src='+resources+',dst=/opt/lab-assets/multimodal,readonly']
        # 外设（平台默认配置，所有实验含自建实验）：启动实验时把 USB 摄像头和声卡
        # （板载录放音、USB 耳麦）透传进容器。运行中新插入的设备需结束后重新进入实验。
        import stat
        for camera in sorted(pathlib.Path('/dev').glob('video[0-9]*')):
            sys_device=pathlib.Path('/sys/class/video4linux')/camera.name/'device'
            if 'usb' in str(sys_device.resolve()).lower() and stat.S_ISCHR(camera.stat().st_mode):
                args+=['--device',str(camera),'--group-add',str(camera.stat().st_gid)]
        sound=pathlib.Path('/dev/snd')
        pcm=sorted(sound.glob('pcmC*')) if sound.is_dir() and not sound.is_symlink() else []
        if pcm:
            args+=['--device','/dev/snd','--group-add',str(pcm[0].stat().st_gid)]

        if p['npu']:
            # Private PID namespace is required for student isolation. Do not
            # expose other experiments' /proc merely to work around driver issues.
            for dev in ['/dev/davinci0','/dev/svm0','/dev/ts_aisle']:
                if os.path.exists(dev):args+=['--device',dev]
            args+=['--device','/dev/davinci_manager_docker:/dev/davinci_manager']
        env=dict(HOME='/workspace/.home',XDG_CACHE_HOME='/workspace/.home/.cache',JUPYTER_CONFIG_DIR='/workspace/.home/.jupyter',JUPYTER_DATA_DIR='/workspace/.home/.local/share/jupyter',JUPYTER_RUNTIME_DIR='/tmp/jupyter-runtime',JUPYTER_PATH='/workspace/.home/.local/share/jupyter:/data/envs/py39/share/jupyter:/usr/local/miniconda3/share/jupyter',NUMBA_CACHE_DIR='/workspace/.home/.cache/numba',JUPYTERLAB_DIR=LAB_APP_DIR,PYTHONDONTWRITEBYTECODE='1',ASCEND_PROCESS_LOG_PATH='/tmp',ASCEND_GLOBAL_LOG_LEVEL='3',OMP_NUM_THREADS='2',OPENBLAS_NUM_THREADS='2',EDGE_PROJECT_ID=p['id'],PYTHONPATH='/data/envs/py39/share/edge-lab-platform')
        from deployment_network import broker_url
        if p['npu']:env['EDGE_NPU_BROKER_URL']=broker_url()
        for k,v in env.items(): args+=['-e',k+'='+v]
        # Config contains the internal token; its source is root-owned, readable only via a file mount.
        args+=['--mount','type=bind,src='+str(self.root(p)/'jupyter-config.json')+',dst=/tmp/edge-jupyter.json,readonly','--entrypoint','/usr/libexec/docker/docker-init','hello-world:latest','--','/usr/bin/bash','-c','. /usr/local/Ascend/ascend-toolkit/set_env.sh; export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/usr/lib64; exec /data/envs/py39/bin/python -B -m jupyterlab --config=/tmp/edge-jupyter.json']
        return args

    def reserve_port(self,p):
        with self.lock:
            assigned={x.get('port') for x in self.state['projects'] if x['id']!=p['id']}
            low,high=EXPERIMENT_PORTS
            for _ in range(500):
                port=low+secrets.randbelow(high-low+1)
                if port not in assigned and port_free(port):
                    p['port']=port
                    return port
            raise RuntimeError('没有可用的实验端口，请稍后重试')

    def launch(self,p):
        try:
            if p['npu']:ensure_shared()
            if not (pathlib.Path(LAB_APP_DIR)/'static'/'index.html').is_file():
                raise RuntimeError('已有 JupyterLab 前端资源缺失：'+LAB_APP_DIR)
            old=self.inspect(p)
            if old and old['State']['Running']:raise RuntimeError('实验仍在运行，不能重复创建运行环境')
            port=p.get('port') if old else None
            if port and (not EXPERIMENT_PORTS[0]<=port<=EXPERIMENT_PORTS[1] or not port_free(port)):
                previous=port;port=None
                with self.lock:self.event('实验端口 '+str(previous)+' 已被占用或不在专用端口段，已自动更换',p['id'])
            if not port:
                port=self.reserve_port(p)
            p['port']=port
            home=self.workspace(p)/'.home'
            if home.is_symlink() or (home.exists() and not home.is_dir()):raise RuntimeError('实验环境目录异常，请重置该实验环境后重试')
            home.mkdir(exist_ok=True);os.chown(home,1000,1000)
            prepare_workspace_layout(self.workspace(p),self.root(p)/'template',dataset_key=(p.get('experiment_info') or {}).get('key') or p.get('builtin_key'))
            prepare_kernel(self.workspace(p));self.own(home)
            cfg={'ServerApp':{'ip':'0.0.0.0','port':port,'port_retries':0,'open_browser':False,'root_dir':'/workspace','base_url':'/notebook/'+p['id']+'/','allow_remote_access':True,'trust_xheaders':True,'shutdown_no_activity_timeout':0,'contents_manager_class':'lesson_contents.LessonContentsManager'},'LabApp':{'app_dir':LAB_APP_DIR,'expose_app_in_browser':True},'IdentityProvider':{'token':p['token']},'MappingKernelManager':{'default_kernel_name':'python3'}}
            cfgfile=self.root(p)/'jupyter-config.json';atomic_json(cfgfile,cfg);os.chown(cfgfile,1000,1000);cfgfile.chmod(0o400)
            if old:
                run(['docker','rm',self.cname(p)]);old=None
            if old:run(['docker','update','--memory',str(p['allocated_gb']*GIB),'--memory-swap',str(p['allocated_gb']*GIB),self.cname(p)])
            else:run(self.docker_args(p),15)
            # A successfully created, not-yet-started replacement container
            # proves that prior container kernels cannot own these old leases.
            retire_training_sessions(self.workspace(p),'Previous container ended; a new container has been created but not started')
            run(['docker','start',self.cname(p)],10)
            end=time.time()+50
            while time.time()<end:
                info=self.inspect(p)
                if not info or not info['State']['Running']:
                    raise RuntimeError('Notebook 启动失败，请查看该实验运行日志')
                try:
                    origin='http://127.0.0.1:'+str(port);base_url='/notebook/'+p['id']+'/'
                    headers={'Authorization':'token '+p['token']}
                    req=urllib.request.Request(origin+base_url+'api/status',headers=headers)
                    with urllib.request.urlopen(req,timeout=2) as r:
                        if r.status!=200:raise RuntimeError('Notebook API 未就绪')
                    with urllib.request.urlopen(urllib.request.Request(origin+base_url+'lab',headers=headers),timeout=3) as r:
                        asset=lab_script_url(r.read(2*1024**2).decode('utf-8','replace'),base_url)
                    with urllib.request.urlopen(urllib.request.Request(origin+asset,headers=headers,method='HEAD'),timeout=3) as r:
                        if 'javascript' not in r.headers.get('Content-Type',''):raise RuntimeError('Notebook 前端脚本未正确提供')
                    break
                except (urllib.error.URLError,TimeoutError,ConnectionError):time.sleep(.5)
            else:raise RuntimeError('Notebook 启动超时')
            with self.lock:
                p.update(status='running',pid=info['State']['Pid'],reason='')
                rid=time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)
                self.state['runs'].append(dict(id=rid,project=p['id'],name=p['name'],started=time.time(),ended=None,result='running',quota_gb=p['allocated_gb']))
                self.state['runs']=self.state['runs'][-1000:];self.event('实验已启动',p['id']);self.save()
        except Exception as e:
            try:run(['docker','rm','-f',self.cname(p)])
            except Exception:pass
            with self.lock:p.update(status='error',reason=str(e),allocated_gb=0,pid=0);self.event('启动失败：'+str(e),p['id']);self.save()

    def start_launch(self,p):
        try:
            threading.Thread(target=self.launch,args=(p,),daemon=True,
                             name='notebook-start-'+p['id']).start()
        except Exception as e:
            with self.lock:
                p.update(status='error',reason=str(e),allocated_gb=0,pid=0)
                self.event('启动失败：'+str(e),p['id']);self.save()

    def tick(self):
        launches=[]
        with self.lock:
            for p in self.state['projects']:
                if p['status']!='running':continue
                info=self.inspect(p)
                if not info or not info['State']['Running']:
                    p.update(status='stopped',allocated_gb=0,pid=0,reason='运行环境已退出，文件已保留');self.finish_run(p,'interrupted');self.event('运行环境退出，资源已回收',p['id']);self.save();continue
                usage=self.usage(p)
                if p.get('elastic'):
                    target=p['allocated_gb']
                    try:
                        if usage>target*GIB*.75 and target<p['max_gb'] and self.used()<self.pool:
                            unconsumed=sum(max(0,x.get('allocated_gb',0)*GIB-self.usage(x)) for x in self.state['projects'])
                            if meminfo()['MemAvailable']-unconsumed>=GIB+512*1024**2:
                                self.resize(p,target+1);self.event('内存压力触发自动扩容至 '+str(target+1)+' GB',p['id']);self.save()
                        elif time.time()-p.get('last_resize',0)>20 and target>p['requested_gb'] and usage<(target-1)*GIB*.5:
                            self.resize(p,target-1);self.event('已归还弹性内存 1 GB',p['id']);self.save()
                        p.pop('resize_error',None)
                    except Exception as e:
                        p['last_resize']=time.time()
                        if p.get('resize_error')!=str(e):
                            p['resize_error']=str(e);self.event('弹性内存调整失败：'+str(e),p['id']);self.save()
            for p in sorted(self.state['projects'],key=lambda x:x.get('queued_at',0)):
                if p['status']!='queued':continue
                reason=''
                if self.used()+p['requested_gb']>self.pool:reason='实验内存池可分配容量不足'
                unconsumed=sum(max(0,x.get('allocated_gb',0)*GIB-self.usage(x)) for x in self.state['projects'])
                if meminfo()['MemAvailable']-unconsumed < p['requested_gb']*GIB+512*1024**2:reason='整机可用内存不足，等待宿主进程释放资源'
                # Opening a Notebook reserves memory, never accelerator time.
                # Actual NPU operators acquire an account-fair task lease.
                p['reason']=reason
                if not reason:
                    p.update(status='starting',allocated_gb=p['requested_gb']);self.save();launches.append(p)
        for p in launches:self.start_launch(p)

    def loop(self):
        while True:
            try:self.tick()
            except Exception as e:
                with self.lock:self.event('调度器：'+str(e));self.save()
            time.sleep(2)
