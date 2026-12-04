"""Group lesson files in Jupyter without moving dependencies or changing student code."""
import json
import os
import re
from pathlib import Path
import secrets
from training_pairs import PAIR_FILE, PAIR_NAMES

LAYOUT_FILE='.edge-lab-layout.json'
OWNER_FILE='.edge-layout-owner.json'
OUTPUTS={'outputs','out','runs','train_ckpt_outputs','BestCheckpoint','BestCheckPoint',
         'result.json','result.png','native-result.json','native-result.jpg',
         'acl-result.json','acl-result.jpg','predictions.csv'}
DUPLICATES={'官方原版.ipynb','运行实验.ipynb','图像分类.ipynb'}
INTERNAL={'aclinit.json','fusion_result.json','official-features.npz',
          'offline_encoder.official.om','offline_encoder_current.om','export_features.py',
          '官方模型来源.json','原生NPU模型来源.json','font-license.txt',
          'verify_dataset.py','verify_dataset_offline.py'}
COMMON_MATERIALS={'parameters.json','config.json','config.yaml','config.yml'}


def _internal(name):
    return name in INTERNAL or name.startswith(('kernel_meta','debug-','verification','conversion')) or name.endswith('.log')


def _own_navigation(path,workspace):
    if hasattr(os,'chown'):
        owner=workspace.stat()
        os.chown(path,owner.st_uid,owner.st_gid,follow_symlinks=False)


def _folder(workspace,label,role):
    for suffix in ['', '（平台）']+[f'（平台{i}）' for i in range(2,10)]:
        p=workspace/(label+suffix)
        if p.is_symlink():continue
        if p.exists():
            try:
                marker=json.loads((p/OWNER_FILE).read_text(encoding='utf-8'))
                if marker==dict(app='edge-lab-platform',role=role):
                    _own_navigation(p,workspace);_own_navigation(p/OWNER_FILE,workspace)
                    return p
            except (OSError,ValueError):pass
            continue
        p.mkdir()
        (p/OWNER_FILE).write_text(json.dumps(dict(app='edge-lab-platform',role=role)))
        _own_navigation(p,workspace);_own_navigation(p/OWNER_FILE,workspace)
        return p
    raise ValueError('没有可用的实验资料目录名称')


def _alias(folder,name):
    p=folder/name;expected='../'+name
    if p.is_symlink():return os.readlink(p)==expected
    if p.exists():return False
    if not (folder.parent/name).exists():return True  # Results may be generated later.
    p.symlink_to(expected)
    _own_navigation(p,folder.parent)
    return True



DATASET_LINKS = {
    'data-imdb': ('数据集-IMDb', 'imdb'),
    'data-barley': ('数据集-PASTIS', 'pastis'),
}


def prepare_dataset_link(workspace, key):
    """Expose shared read-only data beside notebooks without copying or moving it."""
    if key not in DATASET_LINKS:
        return None
    workspace = Path(workspace)
    if workspace.is_symlink() or not workspace.is_dir():
        raise ValueError('无效的实验工作区')
    label, dataset = DATASET_LINKS[key]
    target = '/opt/lab-assets/multimodal/datasets-v1/' + dataset
    # Templates must stay portable: navigation is created only in workspaces,
    # after cloning. Never replace a student file, directory or different link.
    for suffix in ['', '（平台）'] + [f'（平台{i}）' for i in range(2, 10)]:
        link = workspace / (label + suffix)
        if link.is_symlink():
            if os.readlink(link) == target:
                return link.name
            continue
        if link.exists():
            continue
        link.symlink_to(target, target_is_directory=True)
        _own_navigation(link, workspace)
        return link.name
    raise ValueError('没有可用的数据集入口名称')


def prepare_workspace_layout(workspace,template,dataset_key=None):
    workspace=Path(workspace);template=Path(template)
    if workspace.is_symlink() or not workspace.is_dir():raise ValueError('无效的实验工作区')
    dataset_link=prepare_dataset_link(workspace,dataset_key)
    materials=_folder(workspace,'实验资料','materials')
    results=_folder(workspace,'实验结果','results')
    provided={p.name for p in template.iterdir()} if template.is_dir() else set()
    provided.update(name for name in COMMON_MATERIALS if (workspace/name).exists())
    provided-={'main.ipynb',materials.name,results.name,dataset_link}
    entries=[]
    try:
        pair=json.loads((workspace/PAIR_FILE).read_text(encoding='utf8'))
        if pair.get('version')==1 and pair.get('verification')=='passed' and set(pair['files'])==set(PAIR_NAMES):
            entries=[name for name in PAIR_NAMES if (workspace/name).is_file() and not (workspace/name).is_symlink()]
            provided.difference_update(entries)
    except (OSError,ValueError,KeyError,TypeError):pass
    if (workspace/'离线推理实训.ipynb').is_file():
        entries=['离线推理实训.ipynb']
        provided.update(name for name in PAIR_NAMES if (workspace/name).exists())
        provided.discard('离线推理实训.ipynb')
    try:
        offline=json.loads((workspace/'.edge-offline-course.json').read_text(encoding='utf8'))
        selected=offline.get('entry')
        if selected and Path(selected).name==selected and (workspace/selected).is_file():
            entries=[selected];provided.discard(selected)
    except (OSError,ValueError):pass
    hidden=set(INTERNAL);support=[];internal=[]
    hidden.update(p.name for p in workspace.iterdir() if
                  (p.name.startswith(('verification-','conversion-','debug-')) and p.suffix in ('.log','.json'))
                  or re.fullmatch(r'kernel_meta(?:_[A-Za-z0-9]+)?',p.name))
    for name in sorted(provided):
        if name.startswith('.'):continue
        path=workspace/name
        if name.endswith('.ipynb') and path.is_file() and (template/name).is_file():
            # A changed alternate notebook is student work and remains visible.
            if path.read_bytes()!=(template/name).read_bytes():continue
        if _internal(name) or name in DUPLICATES:
            hidden.add(name);internal.append(name);continue
        if name in OUTPUTS:continue
        if _alias(materials,name):hidden.add(name);support.append(name)
    output_aliases=[]
    for name in sorted(OUTPUTS):
        if _alias(results,name):hidden.add(name);output_aliases.append(name)
    value=dict(version=1,entry='main.ipynb',materials=materials.name,results=results.name,
               entry_documents=entries,
               hidden_roots=sorted(hidden),support_files=support,internal_files=internal,
               result_files=output_aliases)
    p=workspace/LAYOUT_FILE;tmp=p.with_name(p.name+'.'+secrets.token_hex(4)+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    _own_navigation(tmp,workspace);tmp.chmod(0o600);tmp.replace(p)
    return value
