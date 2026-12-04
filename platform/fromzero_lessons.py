"""Board NPU curriculum generator; publish only hash-bound verified pairs.

This replaces the legacy CPU/CUDA course generator after all nine courses pass.
It does not overwrite any personal student workspace.
"""
import json,pathlib,shutil
from training_pairs import PAIR_NAMES,PAIR_FILE,read_release,SOURCE

TASKS=[('mm-transformer','从零训练 Transformer 与注意力观察','text',8),
 ('mm-text-classify','从零训练 Transformer 影评分类','text',8),
 ('mm-semantic','从零训练句向量与文本检索','semantic',12),
 ('mm-clip-classify','从零训练微型图文对比模型与分类','clip',20),
 ('mm-clip-retrieval','从零训练微型图文模型与图像检索','clip',20),
 ('mm-traffic-detect','NPU 自训 YOLO 与交通视频检测','detector',3),
 ('mm-traffic-track','自训检测器的交通跟踪与轨迹','detector',3),
 ('mm-traffic-count','自训检测器的双向车流量统计','detector',3),
 ('mm-traffic-events','自训检测器的区域占用与事件分析','detector',3)]
VEHICLE_ENTRY=PAIR_NAMES[0]
LESSONS=[dict(key=key,title=title,task=task,epochs=epochs,group='多媒体机器学习',npu=True,
 gb=5 if task=='detector' else 4,resource_pack='multimodal-v1',from_scratch=True,
 backend='PyTorch · Ascend NPU 训练与推理',minutes=90,training_entry=PAIR_NAMES[0],inference_entry=PAIR_NAMES[1],
 goals=['全部随机初始化，在开发板 NPU 训练网络','直接修改可见的网络、损失与训练循环','使用独立验证与测试数据评价实际效果','原子保存模型、优化器与训练位置，恢复后继续','加载本人自训模型在 NPU 推理；交通规则复用本人检测器'])
 for key,title,task,epochs in TASKS]

def generate(destination,source_root=SOURCE):
    source_root=pathlib.Path(source_root);destination=pathlib.Path(destination)
    # Validate all inputs before writing any teacher assets.
    releases={item['key']:read_release(source_root/item['key']) for item in LESSONS}
    pending=[key for key,release in releases.items() if not release or not release.get('training_acceptance',{}).get('multi_epoch_training')]
    if pending:raise RuntimeError('以下课程尚未完成板端训练验收，保留现有发布内容：'+', '.join(pending))
    destination.mkdir(parents=True,exist_ok=True)
    for item in LESSONS:
        key=item['key'];folder=destination/key;folder.mkdir(exist_ok=True)
        for name in [*PAIR_NAMES,PAIR_FILE,'verification.json']:shutil.copy2(source_root/key/name,folder/name)
        text='# '+item['title']+'\n\n[01 从零实现与训练]('+PAIR_NAMES[0]+')\n\n[02 加载自训模型并推理]('+PAIR_NAMES[1]+')\n\n训练和神经网络推理均在开发板 Ascend NPU 执行。保存实验后结束，原账号重新进入继续。原有学生数据和历史成果保留，具体指标见 Notebook。数据来源与第三方许可记录保留在实验资料中。'
        notebook=dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(name='python3',display_name='Python 3.9 · NPU',language='python')),cells=[dict(cell_type='markdown',metadata={},source=text.splitlines(True))])
        (folder/'main.ipynb').write_text(json.dumps(notebook,ensure_ascii=False,indent=1),encoding='utf8')
        (folder/'README.md').write_text(text,encoding='utf8')
    return LESSONS
