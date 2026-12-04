"""Built-in lab templates; use the platform's existing per-user lifecycle.

Only library/sample assets are copied. Runtime caches and diagnostics are not
part of student workspaces, and updating a teacher template never changes an
existing student's files.
"""
import json,pathlib,shutil,time
from curriculum import LESSONS
from training_pairs import attach_verified_pairs
from fromzero_lessons import LESSONS as MULTIMODAL_LESSONS
LESSONS=LESSONS+MULTIMODAL_LESSONS
COURSES={item['key']:item for item in LESSONS}
from dataset_lessons import LESSONS as DATASET_LESSONS
COURSES.update({item['key']:item for item in DATASET_LESSONS})
DATASET_KEYS={item['key'] for item in DATASET_LESSONS}

VERSION=1
VERSIONS={'mediapipe':2,'mediapipe-video-stream':2,'mediapipe-audio-stream':3,'speech':2,'ms-network':2,'ms-checkpoint':2,'ms-batches':2,'torch-network':2,'npu-timing':2,'acl-memory':2}
SCRATCH_KEYS={item['key'] for item in MULTIMODAL_LESSONS}
VERSIONS.update({key:4 for key in SCRATCH_KEYS})
VERSIONS.update({item['key']:5 for item in MULTIMODAL_LESSONS if item.get('training_entry') and (pathlib.Path('/data/notebooks/课程实验')/item['key']/item['training_entry']).is_file()})
SOURCE=pathlib.Path('/data/notebooks')
REPORT=pathlib.Path('/data/env-setup/npu-experiments/catalog-results.json')
DEFINITIONS=[
 ('environment','Python 3.9 与框架环境检查','开发环境',False,4,'平台内置实验/环境检查','main.ipynb','CPU'),
 ('torch-npu','PyTorch NPU 编程','AI 加速实训',True,4,'平台内置实验/PyTorch-NPU','main.ipynb','PyTorch · Ascend NPU'),
 ('lstm-crf','LSTM+CRF 命名实体识别','算法实验',True,4,'算法实验/01-LSTM-CRF','运行实验.ipynb','MindSpore · Ascend NPU'),
 ('speech','Speech-Recognition 语音识别','算法实验',True,4,'算法实验/02-Speech-Recognition','运行实验.ipynb','Ascend NPU'),
 ('resnet','ResNet 图像分类','算法实验',True,4,'算法实验/03-ResNet50','运行实验.ipynb','MindSpore · Ascend NPU'),
 ('hdr','HDR 图像增强','算法实验',True,3,'算法实验/04-HDR','运行实验.ipynb','Ascend NPU'),
 ('cyclegan','CycleGAN 图像风格迁移','算法实验',True,4,'算法实验/05-CycleGAN','运行实验.ipynb','Ascend NPU'),
 ('yolo','YOLO 目标检测','算法实验',True,4,'算法实验/06-YOLO','运行实验.ipynb','Ascend NPU'),
 ('cnnctc','CNNCTC 文字识别','算法实验',True,3,'算法实验/07-CNNCTC','运行实验.ipynb','Ascend NPU'),
 ('mediapipe','MediaPipe 图像分类','MediaPipe 多媒体实训',True,4,'MediaPipe','图像分类.ipynb','Ascend NPU 推理 · MediaPipe CPU 对照'),
 ('mediapipe-video-stream','MediaPipe 视频实时流式','MediaPipe 多媒体实训',True,2,'MediaPipe','实时流式处理.ipynb','Ascend NPU 实时流式 · MediaPipe CPU 对照'),
 ('mediapipe-audio-stream','MediaPipe 音频实时流式','MediaPipe 多媒体实训',True,2,'MediaPipe','音频实时流式处理.ipynb','CPU 前处理 + Ascend NPU · MediaPipe CPU 对照'),
]
DEFINITIONS += [(item['key'],item['title'],item['group'],item['npu'],item.get('gb',4 if item['npu'] else 2),
                 '课程实验/'+item['key'],'main.ipynb',item['backend']) for item in LESSONS]
EXCLUDED={'__pycache__','.git','.cache','.op_cache','.atc-cache','.home','参考-YOLOv3','profile','history',
          'offline_encoder.official.om','offline_encoder_current.om','official-features.npz','export_features.py'}

DEFINITIONS += [(item['key'],item['title'],item['group'],True,4,
                 '数据集实验/'+item['key'],'main.ipynb',item['backend']) for item in DATASET_LESSONS]

VERSIONS.update({'data-imdb':3,'data-barley':2})

def read_results():
 try:return json.loads(REPORT.read_text(encoding='utf-8')).get('experiments',{})
 except (OSError,ValueError):return {}

def annotate_python_workbench(scheduler):
 """Describe the original free-practice template and its existing private instances."""
 templates={p['id'] for p in scheduler.state['projects'] if p.get('is_template') and p.get('name')=='Python 开发与数据分析' and p.get('group')=='基础实训'}
 for p in scheduler.state['projects']:
  if p['id'] not in templates and p.get('source_template') not in templates:continue
  p['experiment_info']=dict(key='python-workbench',backend='Python 3.9 · CPU',recommended_gb=2,
   verified=False,verification_label='自主练习',checked_at=None,source_url='',duration_minutes=60,
   detail='Python 编程与数据分析的综合自主练习入口。初始 Notebook 提供 Python 版本与环境检查，可在此编写代码，使用 NumPy、pandas 和 Matplotlib 完成数据处理、统计分析与可视化。建议依次完成：运行环境检查、编写程序、整理数据、分析与绘图、保存实验。',
   objectives=['熟悉 Notebook 代码编写、分步执行与输出查看',
    '运用变量、列表、字典、条件、循环和函数组织 Python 程序',
    '使用 NumPy 数组和 pandas 表格完成数据筛选、缺失值处理及分组统计',
    '使用 Matplotlib 绘制图表并分析结果',
    '保存 Notebook 与数据文件，结束后通过原账号继续实验'])

def annotate_acl_workbench(scheduler):
 """AscendCL 基础实验：自主练习模板及学生由此创建的实验。"""
 templates={p['id'] for p in scheduler.state['projects'] if p.get('is_template') and p.get('name')=='AscendCL 基础实验' and p.get('group')=='AI 加速实训'}
 for p in scheduler.state['projects']:
  if p['id'] not in templates and p.get('source_template') not in templates:continue
  p['experiment_info']=dict(key='acl-workbench',backend='AscendCL · Ascend NPU',recommended_gb=2,
   verified=True,verification_label='自主练习 · AscendCL',checked_at=None,source_url='',duration_minutes=60,
   detail='AscendCL 编程的自主练习入口。在开发板 NPU 上练习运行资源管理、内存申请与数据传输、OM 模型加载与推理执行，可自行编写代码并保存结果。',
   objectives=['完成 AscendCL 初始化、设备与上下文的申请和释放',
    '在 Host 与 Device 之间申请内存并完成数据拷贝',
    '加载 OM 模型，构造输入输出数据集并执行推理',
    '读取推理结果，记录耗时并与 CPU 结果对照',
    '按顺序释放资源，保存 Notebook 与实验结果'],
   steps=['运行初始 Notebook，确认 NPU 设备与环境可用',
    '编写资源初始化与释放代码，观察返回码',
    '完成内存申请、数据拷贝与模型推理',
    '整理结果与耗时，保存实验'])

def public_info(definition,results):
 key,title,group,npu,gb,rel,nb,backend=definition
 row=results.get(key,{})
 verified=row.get('status')=='pass' and row.get('device')==('NPU' if npu else 'CPU')
 source_url=str(row.get('source_url',''))
 if not source_url.startswith(('https://','http://')):source_url=''
 course=COURSES.get(key,{})
 if not source_url:source_url=course.get('source','')
 return dict(key=key,backend=backend,recommended_gb=gb,verified=verified,
             verification_label='已验证' if verified else '待验证',
             detail=str(row.get('detail','包含讲解、可运行示例、课堂练习、参考实现和结果自检。' if course else '按实验导学完成操作、参数对比与结果分析。')),
             checked_at=row.get('checked_at'),source_url=source_url,
             objectives=course.get('goals',[]),duration_minutes=course.get('minutes'),
             training_entry=(course.get('training_entry','从零训练.ipynb') if (SOURCE/rel/course.get('training_entry','从零训练.ipynb')).is_file() else '从零训练.ipynb') if course.get('from_scratch') else None,
             initialization='random' if course.get('from_scratch') else None)

def portable_text(text,source):
 # The application exposes only /workspace inside each isolated container.
 # Replace the source notebook's cwd with the private project workspace.
 for prefix in [str(source),str(source).replace('\\','/')]:
  text=text.replace("os.chdir('"+prefix+"')","os.chdir('/workspace')")
  text=text.replace('os.chdir("'+prefix+'")',"os.chdir('/workspace')")
 return text

def copy_assets(source,target,main_name):
 source=source.resolve()
 if not source.is_relative_to(SOURCE.resolve()):raise ValueError('内置实验资源超出允许目录')
 if not (source/main_name).is_file():raise ValueError('缺少内置实验 Notebook')
 for p in source.rglob('*'):
  rel=p.relative_to(source)
  if p.is_symlink() or any(x in EXCLUDED or x.startswith('kernel_meta') for x in rel.parts):continue
  if p.name.startswith(('debug-','acl-raw','conversion','verification')) or p.suffix in ('.log','.o','.bin.tmp'):continue
  dst=target/rel;dst.parent.mkdir(parents=True,exist_ok=True)
  if p.is_dir():dst.mkdir(exist_ok=True);continue
  if p.suffix=='.ipynb':
   nb=json.loads(p.read_text(encoding='utf-8'))
   for cell in nb.get('cells',[]):
    cell['source']=portable_text(''.join(cell.get('source',[])),source).splitlines(True)
    if cell.get('cell_type')=='code':cell.update(outputs=[],execution_count=None)
   nb.setdefault('metadata',{})['kernelspec']={'name':'python3','display_name':'Python 3.9 开发环境','language':'python'}
   dst.write_text(json.dumps(nb,ensure_ascii=False,indent=1),encoding='utf-8')
  elif p.suffix=='.py':dst.write_text(portable_text(p.read_text(encoding='utf-8'),source),encoding='utf-8')
  else:shutil.copy2(p,dst)
 shutil.copy2(target/main_name,target/'main.ipynb') if main_name!='main.ipynb' else None

def ensure_catalog(scheduler):
 results=read_results()
 with scheduler.lock:
  for d in DEFINITIONS:
   key,title,group,npu,gb,rel,nb,backend=d
   source=SOURCE/rel
   if not (source/nb).is_file():continue
   p=next((x for x in scheduler.state['projects'] if x.get('builtin_key')==key and x.get('is_template')),None)
   if p is None:
    ident=scheduler.create(title,group,npu,min(gb,scheduler.pool),is_template=True,resource_pack=COURSES.get(key,{}).get('resource_pack'))
    p=scheduler.project(ident);p['builtin_key']=key
   version=VERSIONS.get(key,VERSION)
   if p.get('catalog_version')!=version:
    root=scheduler.root(p);stage=root/('catalog-staging-'+str(time.time_ns()))
    stage.mkdir()
    try:
     copy_assets(source,stage,nb)
     template=root/'template';backup=root/'history'/('template-'+str(time.time_ns()))
     if not template.exists():
      previous=sorted((root/'history').glob('template-*'))
      if previous:previous[-1].rename(template)
     if template.exists():template.rename(backup)
     try:stage.rename(template)
     except Exception:
      if backup.exists():backup.rename(template)
      raise
     # This workspace belongs only to the immutable teacher template.
     shutil.copytree(template,scheduler.workspace(p),dirs_exist_ok=True)
     scheduler.own(scheduler.workspace(p));p['catalog_version']=version
    except Exception:
     if stage.exists():shutil.rmtree(stage)
     raise
   if p.get('group')=='官方算法实验':p['group']=group
   if key in SCRATCH_KEYS:p['name']=title
   p['experiment_info']=public_info(d,results)
   if key.startswith('mediapipe'):p['group']=group;p['npu']=bool(npu)
   if key in DATASET_KEYS:p['resource_pack']='multimodal-v1'
  for instance in scheduler.state['projects']:
   if (instance.get('experiment_info') or {}).get('key') in {d[0] for d in DEFINITIONS} and instance.get('group')=='官方算法实验':instance['group']='算法实验'
   key=(instance.get('experiment_info') or {}).get('key')
   if instance.get('source_template') and key and key.startswith('mediapipe'):
    d0=next(d for d in DEFINITIONS if d[0]==key);instance['group']=d0[2];instance['npu']=bool(d0[3]);instance['experiment_info']=public_info(d0,results)
   if instance.get('source_template') and key in COURSES:
    instance['experiment_info']=public_info(next(d for d in DEFINITIONS if d[0]==key),results)
  attach_verified_pairs(scheduler)
  annotate_python_workbench(scheduler)
  annotate_acl_workbench(scheduler)
  from offline_lessons import attach_offline_lessons
  attach_offline_lessons(scheduler)
  label_courses(scheduler)
  scheduler.save()

COURSE_LABELS={
 'python-workbench':'自主练习 · Python 与数据分析',
 'acl-workbench':'自主练习 · AscendCL',
 'py-types':'基础练习 · 语法与类型',
 'py-control':'基础练习 · 流程控制',
 'py-collections':'基础练习 · 数据结构',
 'py-functions':'基础练习 · 函数与作用域',
 'py-text':'基础练习 · 文本解析',
 'py-files':'基础练习 · 文件读写',
 'py-errors':'基础练习 · 异常与日志',
 'py-oop':'基础练习 · 面向对象',
 'py-modules':'基础练习 · 模块与测试',
 'py-numpy':'数据分析 · 数组计算',
 'py-pandas':'数据分析 · 清洗与统计',
 'py-project':'综合项目 · 数据分析',
 'torch-npu':'编程实训 · PyTorch NPU',
 'torch-network':'编程实训 · 网络推理',
 'ms-tensors':'编程实训 · 张量与算子',
 'ms-network':'编程实训 · 网络建模',
 'ms-batches':'编程实训 · 批处理推理',
 'ms-checkpoint':'编程实训 · 模型存取',
 'acl-memory':'编程实训 · 内存与传输',
 'ai-preprocess':'编程实训 · 预处理与指标',
 'npu-timing':'性能测评 · 计时与校验',
 'lstm-crf':'推理实训 · 序列标注',
 'speech':'推理实训 · 语音转写',
 'resnet':'推理实训 · 图像分类',
 'hdr':'推理实训 · 图像增强',
 'cyclegan':'推理实训 · 风格迁移',
 'yolo':'推理实训 · 目标检测',
 'cnnctc':'推理实训 · 文字识别',
 'mediapipe':'对照实验 · NPU 与 CPU',
 'mediapipe-video-stream':'流式实训 · 视频',
 'mediapipe-audio-stream':'流式实训 · 音频',
 'mm-clip-classify':'多模态 · 零样本分类',
 'mm-clip-retrieval':'多模态 · 图文检索',
 'mm-semantic':'自然语言 · 语义检索',
 'mm-text-classify':'自然语言 · 情感分类',
 'mm-transformer':'原理实验 · 注意力机制',
 'mm-traffic-detect':'场景应用 · 车辆检测',
 'mm-traffic-track':'场景应用 · 多目标跟踪',
 'mm-traffic-count':'场景应用 · 流量计数',
 'mm-traffic-events':'场景应用 · 事件分析',
 'data-barley':'数据集实训 · 遥感分割',
 'data-imdb':'数据集实训 · 影评分类',
}

def course_label(project):
 """主界面/导学中显示的课程类型标签（配套课程统一口径，自建实验为自主练习）。"""
 e=project.get('experiment_info') or {}
 if e.get('verification_label')=='自主练习' and not e.get('key'):return None
 if e.get('key') in COURSE_LABELS:return COURSE_LABELS[e['key']]
 if e.get('course_mode')=='offline_inference' or e.get('verification_scope')=='offline_workflow' or str(e.get('key','')).startswith('mediapipe'):
  return '配套课程 · NPU 推理'
 if e.get('training_entry') or e.get('training_chain_verified') or e.get('pending_board_training') or e.get('training_acceptance'):
  return '配套课程 · NPU 训练'
 return '配套课程 · NPU' if project.get('npu') else '配套课程'

def label_courses(scheduler):
 for p in scheduler.state['projects']:
  e=p.get('experiment_info')
  if not e:continue
  label=course_label(p)
  if not label:continue
  e['verification_label']=label;e['verified']=True
  if e.get('detail')=='按实验导学完成操作、参数对比与结果分析。':e['detail']='按实验导学完成操作、参数对比与结果分析。'

def prepare_kernel(workspace):
 """Create a project-local kernel without following student-controlled links."""
 workspace=pathlib.Path(workspace)
 parent=workspace
 for part in ['.home','.local','share','jupyter','kernels','python3']:
  parent=parent/part
  if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
   raise ValueError('实验内核目录异常，请重置运行环境后重试')
  parent.mkdir(exist_ok=True)
 target=parent/'kernel.json'
 if target.is_symlink():raise ValueError('实验内核配置不能是符号链接')
 env=dict(NUMBA_CACHE_DIR='/workspace/.home/.cache/numba',
          OMP_NUM_THREADS='2',OPENBLAS_NUM_THREADS='2',
          TF_NUM_INTRAOP_THREADS='2',TF_NUM_INTEROP_THREADS='1',
          NUMBA_NUM_THREADS='2',TE_PARALLEL_COMPILER='1',MAX_COMPILE_CORE_NUMBER='1',MS_BUILD_PROCESS_NUM='1',
          PATH='/data/envs/py39/bin:/usr/local/miniconda3/bin:/usr/local/Ascend/ascend-toolkit/latest/bin:/usr/local/Ascend/ascend-toolkit/latest/compiler/ccec_compiler/bin:/usr/bin:/bin')
 target.write_text(json.dumps(dict(argv=['/data/envs/py39/bin/python','-m','edge_npu_kernel','-f','{connection_file}'],
               display_name='Python 3.9 开发环境',language='python',env=env),ensure_ascii=False,indent=2),encoding='utf-8')
 return target
