"""Publish verified lesson pairs without overwriting existing student notebooks."""
import copy
import hashlib
import json
import os
from pathlib import Path

from durability import atomic_bytes

PAIR_FILE = '.edge-course-pair.json'
PAIR_NAMES = ('01-从零实现与训练.ipynb', '02-加载自训模型并推理.ipynb')
SOURCE = Path('/data/edge-lab-platform/verified-lessons')
BOARD_TRAINING_KEYS={'resnet','lstm-crf','cnnctc','yolo','cyclegan','speech','hdr','data-imdb','data-barley',
 'mm-transformer','mm-text-classify','mm-semantic','mm-clip-classify','mm-clip-retrieval',
 'mm-traffic-detect','mm-traffic-track','mm-traffic-count','mm-traffic-events'}


def digest(raw): return hashlib.sha256(raw).hexdigest()


def verification_fields(acceptance):
    trained=acceptance.get('status')=='passed' and acceptance.get('multi_epoch_training') is True and acceptance.get('held_out_evaluation') is True
    poor_quality=acceptance.get('quality_status')=='not_accepted'
    transferred=bool(acceptance.get('source_training'))
    if transferred:
        # A successful transferred-model continuation cannot certify random
        # initialization on the board, even when its final quality is good.
        return dict(training_chain_verified=True,training_verified=trained,verified=False,
            verification_label=('NPU流程已验证 · 效果待改进' if poor_quality else 'NPU 续训/推理已实测 · 从零训练待验收') if trained else 'NPU 训练适配中',
            quality_pending=poor_quality,from_scratch_verified=False,source_training=copy.deepcopy(acceptance['source_training']))
    label=('NPU流程已验证 · 效果待改进' if poor_quality else '多轮训练/推理已实测') if trained else 'NPU 链路已验证 · 训练评估待验收'
    return dict(training_chain_verified=True,training_verified=trained,verified=trained and not poor_quality,verification_label=label,quality_pending=poor_quality)


def mark_pending_board_training(scheduler,source_root):
    """Old inference-only reports cannot certify the new board training scope."""
    for project in scheduler.state['projects']:
        info=copy.deepcopy(project.get('experiment_info') or {})
        key=project.get('builtin_key') or info.get('key')
        if (Path(source_root).parent/'offline-lessons'/str(key)/'course.json').is_file():continue
        if key not in BOARD_TRAINING_KEYS or read_release(Path(source_root)/key):continue
        info.update(verified=False,training_verified=False,training_chain_verified=False,pending_board_training=True,
                    verification_label='板端 NPU 训练适配中')
        project['experiment_info']=info


def read_release(folder):
    if folder.is_symlink() or not folder.is_dir(): return None
    try:
        release=json.loads((folder/PAIR_FILE).read_text(encoding='utf8'))
        if release.get('version')!=1 or release.get('verification')!='passed': return None
        if set(release['files'])!=set(PAIR_NAMES): return None
        for name,expected in release['files'].items():
            path=folder/name
            if path.is_symlink() or digest(path.read_bytes())!=expected: return None
            notebook=json.loads(path.read_text(encoding='utf8'))
            if not isinstance(notebook.get('cells'),list): return None
        evidence=folder/'verification.json'
        if evidence.is_symlink() or digest(evidence.read_bytes())!=release['verification_sha256']: return None
        proof=json.loads(evidence.read_text(encoding='utf8'))
        if proof.get('status')!='passed' or proof.get('notebooks')!=release['files']: return None
        return release
    except (OSError,ValueError,KeyError,TypeError): return None


def pair_entries(folder,release):
    """A newer pair can coexist with the original saved student documents."""
    try:
        marker=json.loads((Path(folder)/PAIR_FILE).read_text(encoding='utf8'))
        update=marker.get('available_update') or {}
        relative=update.get('directory','')
        import re
        if update.get('files')==release['files'] and re.fullmatch(r'课程更新/版本[1-9][0-9]{0,3}-[a-f0-9]{8}',relative):
            return tuple(relative+'/'+name for name in PAIR_NAMES)
    except (OSError,ValueError,TypeError):pass
    return PAIR_NAMES


def install_pair(folder,source,release,*,teacher=False):
    """Skip the entire pair on a filename collision; preserve saved student work."""
    folder=Path(folder)
    if folder.is_symlink() or not folder.is_dir(): return False
    try:
        previous=json.loads((folder/PAIR_FILE).read_text(encoding='utf8'))
        installed=previous.get('key')==release['key'] and previous.get('files')==release['files'] and previous.get('verification_sha256')==release['verification_sha256']
        known=previous.get('key')==release['key'] and set(previous.get('files',{}))==set(PAIR_NAMES)
    except (OSError,ValueError,TypeError): installed=False;known=False;previous={}
    replace=set();preserved=[]
    same_source=known and previous.get('files')==release['files']
    for name in PAIR_NAMES:
        target=folder/name
        if target.is_symlink(): return False
        if target.exists() and (not target.is_file() or digest(target.read_bytes())!=release['files'][name]):
            if not target.is_file():return False
            if installed or same_source:continue  # The student edited this source version.
            if known:
                if digest(target.read_bytes())==previous['files'][name]:replace.add(name)
                else:preserved.append(name)
                continue  # Changed student documents remain byte-for-byte intact.
            return False
    # Performance releases are opt-in for existing student instances, including
    # untouched starter notebooks. Never replace their old source or checkpoint.
    if known and not installed and not teacher and release.get('preserve_existing_students'):
        preserved=list(PAIR_NAMES)
    if preserved and known:
        # Keep the entire old pair together: mixing old training with new
        # inference could load a checkpoint from an incompatible architecture.
        revision=release.get('course_revision',1)
        if not isinstance(revision,int) or not 1<=revision<=9999:return False
        suffix=digest(json.dumps(release['files'],sort_keys=True).encode())[:8]
        relative='课程更新/版本'+str(revision)+'-'+suffix
        parent=folder/'课程更新';destination=folder/relative
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):return False
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):return False
        parent.mkdir(exist_ok=True);destination.mkdir(exist_ok=True)
        if os.name=='posix' and os.geteuid()==0:
            os.chown(parent,1000,1000);os.chown(destination,1000,1000)
        if not install_pair(destination,source,release):return False
        marker=copy.deepcopy(previous)
        marker['available_update']=dict(directory=relative,files=release['files'],course_revision=revision)
        atomic_bytes(folder/PAIR_FILE,json.dumps(marker,ensure_ascii=False,indent=2).encode('utf8'),0o644)
        if os.name=='posix' and os.geteuid()==0:os.chown(folder/PAIR_FILE,1000,1000)
        return True
    for name in PAIR_NAMES:
        if not (folder/name).exists() or name in replace:
            atomic_bytes(folder/name,(source/name).read_bytes(),0o644)
            if os.name=='posix' and os.geteuid()==0: os.chown(folder/name,1000,1000)
    atomic_bytes(folder/PAIR_FILE,json.dumps(release,ensure_ascii=False,indent=2).encode('utf8'),0o644)
    if os.name=='posix' and os.geteuid()==0: os.chown(folder/PAIR_FILE,1000,1000)
    if teacher:
        main=folder/'main.ipynb'
        if main.is_symlink(): return False
        # Only immutable teacher-template entries are replaced; originals are retained.
        previous=folder/'原推理演示.ipynb'
        if main.is_file() and not previous.exists():
            atomic_bytes(previous,main.read_bytes(),0o644)
        text='# '+release['title']+'\n\n按顺序完成两份独立 Notebook。\n\n[01 从零实现与训练]('+PAIR_NAMES[0]+')\n\n[02 加载自训模型并推理]('+PAIR_NAMES[1]+')\n\n课程包含多批次训练、独立评价、检查点与续训；具体样本规模和验证状态见课程说明与 Notebook。程序运行成功不等同于精度达标。模型原子落盘，平台保存后可结束，原账号下次进入继续。\n\n原有参考资料、许可和推理演示保留在实验资料中。'
        nb=dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(name='python3',display_name='Python 3.9 · NPU',language='python')),
                cells=[dict(cell_type='markdown',metadata={},source=text.splitlines(True))])
        atomic_bytes(main,json.dumps(nb,ensure_ascii=False,indent=1).encode('utf8'),0o644)
    return True


def attach_verified_pairs(scheduler,source_root=SOURCE):
    source_root=Path(source_root)
    mark_pending_board_training(scheduler,source_root)
    if not source_root.is_dir() or source_root.is_symlink(): return
    for source in sorted(source_root.iterdir()):
        if (source_root.parent/'offline-lessons'/source.name/'course.json').is_file():continue
        release=read_release(source)
        if not release or release.get('key')!=source.name: continue
        for project in scheduler.state['projects']:
            key=project.get('builtin_key') or (project.get('experiment_info') or {}).get('key')
            if key!=release['key']: continue
            root=scheduler.root(project)
            if root.is_symlink(): continue
            teacher=bool(project.get('is_template'))
            folders=[scheduler.workspace(project)]+([root/'template'] if teacher else [])
            if not all(install_pair(folder,source,release,teacher=teacher) for folder in folders): continue
            info=copy.deepcopy(project.get('experiment_info') or {})
            acceptance=release.get('training_acceptance') or {}
            validation=verification_fields(acceptance)
            entries=pair_entries(scheduler.workspace(project),release)
            info.update(backend=release.get('backend','PyTorch · Ascend NPU'),training_entry=entries[0],inference_entry=entries[1],
                        course_revision=release.get('course_revision',1),course_update_available=entries!=PAIR_NAMES,
                        **validation,initialization='source_random_then_npu' if acceptance.get('source_training') else 'random',pending_board_training=not validation['training_verified'],
                        detail=release['detail'],objectives=release['objectives'])
            info['training_acceptance']=copy.deepcopy(acceptance) if validation['training_verified'] else None
            if release.get('verification_label'):info['verification_label']=release['verification_label']
            if release.get('resource_pack')=='multimodal-v1':project['resource_pack']='multimodal-v1'
            recommended=release.get('recommended_gb',info.get('recommended_gb',4))
            if isinstance(recommended,int) and 1<=recommended<=scheduler.pool:
                info['recommended_gb']=recommended
                if project.get('status') in ('stopped','error') and project.get('requested_gb',0)<recommended:
                    project['requested_gb']=recommended
                    project['max_gb']=max(recommended,project.get('max_gb',recommended))
            project['experiment_info']=info
