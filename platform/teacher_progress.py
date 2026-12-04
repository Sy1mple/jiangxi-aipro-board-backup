"""Read-only teacher view of students' persisted step self-assessments."""
import asyncio,json,math,os,re,stat,time
from pathlib import Path
import tornado.web

BASE=Path(os.environ.get('EDGE_LAB_DATA','/data/edge-lab-platform'))
HERE=Path(__file__).resolve().parent
ADMIN='HwHiAiUser'
DEFAULT_STEPS=['阅读实验说明，明确本次目标','按顺序运行示例并检查输出','完成练习或参数对比','整理结果和实验记录']

def read_json(path,limit=1024*1024):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>limit:raise ValueError('Invalid metadata file')
        return json.loads(stream.read(limit+1)),info.st_mtime

def step_id(index,text):
    value=2166136261
    for char in text:value=((value^ord(char))*16777619)&0xffffffff
    return 'step-'+str(index)+'-'+format(value,'x')

def finite(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)

def snapshot(base=BASE,here=HERE):
    base=Path(base);state,_=read_json(base/'state.json',16*1024*1024)
    accounts,_=read_json(base/'accounts.json');students=sorted(name for name in accounts if name!=ADMIN)
    guides={};guidefile=Path(here)/'course_guides.html'
    if guidefile.is_file():
        raw=guidefile.read_text(encoding='utf8');guides=json.loads(raw.split('const COURSE_GUIDES=',1)[1].rsplit(';',1)[0])
    rows=[];started=set()
    for project in state['projects']:
        owner=project.get('owner');ident=project.get('id','')
        if project.get('is_template') or owner not in students or not re.fullmatch('[a-f0-9]{16}',ident):continue
        started.add(owner);info=project.get('experiment_info') or {};e={**info,**guides.get(info.get('key'),{})}
        texts=e.get('steps') or DEFAULT_STEPS;texts=[s for s in texts if isinstance(s,str) and s]
        if not texts:texts=DEFAULT_STEPS
        steps=[dict(id=step_id(i,text),text=text,checked=False) for i,text in enumerate(texts)]
        root=base/'projects'/ident;workspace=root/'workspace';record=None;modified=None;error=None
        if root.is_symlink() or workspace.is_symlink():error='工作区路径异常'
        else:
            for index in range(10):
                name='实验完成进度.json' if index==0 else f'实验完成进度（平台{index}）.json'
                try:
                    value,stamp=read_json(workspace/name,65536)
                    if value.get('app')!='edge-lab-learning-progress' or value.get('version')!=1 or value.get('project')!=ident or not isinstance(value.get('checked'),dict):continue
                    record=value;modified=stamp;break
                except FileNotFoundError:continue
                except (OSError,ValueError,TypeError,AttributeError):continue
        saved=project.get('saved_at') or 0
        try:
            durable,_=read_json(root/'progress.json')
            if durable.get('project')==ident and durable.get('owner')==owner and finite(durable.get('saved_at')):saved=durable['saved_at']
        except (OSError,ValueError,TypeError,AttributeError):pass
        if record:
            for item in steps:item['checked']=record['checked'].get(item['id']) is True
        checked=sum(s['checked'] for s in steps);required=(record or {}).get('required_save_after',0)
        complete=bool(record and record.get('completion_requested') is True and checked==len(steps) and finite(required) and finite(saved) and saved>required)
        phase='complete' if complete else 'pending' if checked==len(steps) else 'progress' if checked else 'unrecorded'
        rows.append(dict(owner=owner,project=ident,name=project['name'],group=project.get('group',''),
            runtime=project.get('status','stopped'),learning_state=phase,checked=checked,total=len(steps),
            percent=round(checked/len(steps)*100),steps=steps,updated_at=modified,saved_at=saved or None,
            completed=complete,recorded=record is not None,error=error))
    for owner in students:
        if owner not in started:rows.append(dict(owner=owner,project=None,name='尚未创建实验实例',group='',runtime='none',learning_state='not_started',checked=0,total=0,percent=0,steps=[],updated_at=None,saved_at=None,completed=False,recorded=False,error=None))
    rows.sort(key=lambda r:(r['owner'],r['name'],r['project'] or ''))
    return dict(students=students,rows=rows,generated_at=time.time(),scope='student_self_assessment',summary=dict(
        students=len(students),experiments=sum(bool(r['project']) for r in rows),running=sum(r['runtime']=='running' for r in rows),
        completed=sum(r['completed'] for r in rows),pending=sum(r['learning_state']=='pending' for r in rows)))

class TeacherBase(tornado.web.RequestHandler):
    def set_default_headers(self):
        self.set_header('Cache-Control','no-store');self.set_header('X-Content-Type-Options','nosniff')
        self.set_header('X-Frame-Options','SAMEORIGIN');self.set_header('Referrer-Policy','same-origin')
    def prepare(self):
        value=self.get_secure_cookie('edge_session',max_age_days=.5)
        if not value:
            if self.request.path.startswith('/api/'):raise tornado.web.HTTPError(401)
            self.redirect('/login?next=/teaching');return
        try:user=value.decode('utf8')
        except UnicodeDecodeError:raise tornado.web.HTTPError(401)
        if user!=ADMIN:raise tornado.web.HTTPError(403,reason='仅教师管理员可查看学生进度')
    def write_error(self,status_code,**kwargs):
        self.set_header('Content-Type','application/json; charset=UTF-8')
        self.finish(json.dumps(dict(error='请先登录教师账号' if status_code==401 else '无权查看学生进度' if status_code==403 else '教学进度暂时不可用'),ensure_ascii=False))

class TeacherPage(TeacherBase):
    def get(self):self.render('teaching.html')

class TeacherData(TeacherBase):
    async def get(self):self.write(await asyncio.to_thread(snapshot))

def install(application):
    if getattr(application,'_edge_teacher_progress_installed',False):return True
    application.add_handlers(r'.*',[(r'/teaching/?',TeacherPage),(r'/api/teaching-progress',TeacherData)])
    application._edge_teacher_progress_installed=True
    return True
