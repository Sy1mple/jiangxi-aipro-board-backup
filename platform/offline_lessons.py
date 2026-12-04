"""Offline inference is the default course; retain prior notebooks as optional material."""
import copy
import hashlib
import json
from pathlib import Path
from durability import atomic_bytes

ENTRY = '离线推理实训.ipynb'
SOURCE = Path('/data/edge-lab-platform/offline-lessons')
KEYS = {'data-imdb','data-barley','lstm-crf','speech','resnet','hdr','cyclegan','yolo','cnnctc','mediapipe',
        'mm-transformer','mm-text-classify','mm-semantic','mm-clip-classify','mm-clip-retrieval',
        'mm-traffic-detect','mm-traffic-track','mm-traffic-count','mm-traffic-events'}


def code_digest(raw):
    cells=json.loads(raw)['cells']
    code=[''.join(c['source']) for c in cells if c['cell_type']=='code']
    return hashlib.sha256(json.dumps(code,ensure_ascii=False).encode('utf8')).hexdigest()


def attach_offline_lessons(scheduler, source=SOURCE):
    for project in scheduler.state['projects']:
        old = project.get('experiment_info') or {}
        key = project.get('builtin_key') or old.get('key')
        if key not in KEYS:
            continue
        folder = Path(source)/key
        if not (folder/'course.json').is_file():
            continue
        course = json.loads((folder/'course.json').read_text(encoding='utf8'))
        raw = (folder/ENTRY).read_bytes()
        if hashlib.sha256(raw).hexdigest() != course['notebook_sha256']:
            raise ValueError('离线课程校验失败: '+key)
        entry=course.get('entry',ENTRY)
        if Path(entry).name!=entry or not entry.endswith('.ipynb'):raise ValueError('无效的课程入口')
        if course.get('resource_pack')=='multimodal-v1':project['resource_pack']='multimodal-v1'
        teacher = bool(project.get('is_template'))
        edited_previous=False
        destinations = [scheduler.workspace(project)]
        if teacher:
            destinations.append(scheduler.root(project)/'template')
        for destination in destinations:
            destination = Path(destination)
            if not destination.is_dir() or destination.is_symlink():
                continue
            target = destination/entry
            marker=destination/'.edge-offline-course.json'
            try:
                previous=json.loads(marker.read_text(encoding='utf8')).get('sha256')
            except (OSError,ValueError):
                previous=None
            if not teacher and (destination/ENTRY).is_file() and previous:
                edited_previous=hashlib.sha256((destination/ENTRY).read_bytes()).hexdigest()!=previous
            # A separate entry preserves every student's original main/training documents.
            if target.is_symlink() or marker.is_symlink():
                raise ValueError('离线课程入口不能为符号链接')
            untouched=target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest()==previous
            if teacher or not target.exists() or untouched:
                atomic_bytes(target, raw, 0o644)
                scheduler.own(target)
                atomic_bytes(marker,json.dumps(dict(sha256=course['notebook_sha256'],entry=entry)).encode(),0o644)
                scheduler.own(marker)
            if teacher:
                atomic_bytes(destination/'main.ipynb', (folder/'main.ipynb').read_bytes(), 0o644)
                scheduler.own(destination/'main.ipynb')
        info = copy.deepcopy(old)
        info.update(course['info'])
        info.update(course_mode='offline_inference', training_entry=None,
                    inference_entry=entry, guide_entry='main.ipynb', course_update_available=False)
        # Training evidence is retained but no longer presented as inference acceptance.
        info['training_acceptance'] = None
        info['training_chain_verified'] = False
        if key!='mediapipe':
            info['training_verified']=False
            info['inference_revision']=course.get('version')
        info['pending_board_training'] = False
        info['initialization'] = None
        project['experiment_info'] = info
        if teacher or project.get('name') in course.get('previous_titles',[]):
            project['name'] = course['title']
        if (old.get('course_mode') != 'offline_inference' or old.get('inference_entry') != entry) and project.get('status') not in ('running','starting','stopping'):
            previous=project.get('last_document')
            if not edited_previous and previous in (None,ENTRY,'main.ipynb','从零训练.ipynb','01-从零实现与训练.ipynb','02-加载自训模型并推理.ipynb','车辆从零训练（增强版）.ipynb'):
                project['previous_course_document']=previous
                project['last_document']=entry
        if teacher:
            project['npu'] = True  # MediaPipe 图像分类也已改为 NPU（OM）推理
            if project.get('status') not in ('running','starting','stopping'):
                project['requested_gb']=info.get('recommended_gb',4)

