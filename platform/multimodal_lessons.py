"""Nine offline Transformer, CLIP and road-video teaching experiments."""
import json,pathlib,textwrap,uuid
LESSONS=[]
GROUP='多媒体机器学习'
def section(title,explanation,code):return title,explanation,textwrap.dedent(code).strip()+'\n'
def lesson(key,title,goals,sections,exercise,solution,source,minutes=50):
    LESSONS.append(dict(key=key,title=title,group=GROUP,backend='PyTorch · Ascend NPU（预处理与可视化 CPU）',npu=True,
        resource_pack='multimodal-v1',gb=6,goals=goals,sections=sections,exercise=exercise,solution=textwrap.dedent(solution).strip()+'\n',source=source,minutes=minutes))

BOOT='''import os,sys,json,time
from pathlib import Path
ASSETS=Path('/opt/lab-assets/multimodal')
assert (ASSETS/'provenance.json').is_file(), '共享课程资源未挂载，请从平台的对应实验入口启动'
sys.path.insert(0,str(ASSETS/'python'))
from lab_multimodal import config,save_json,output_folder
import numpy as np
import matplotlib.pyplot as plt
plt.close('all')
from IPython.display import display,Image,FileLink
provenance=json.loads((ASSETS/'provenance.json').read_text(encoding='utf-8'))
print('资源版本:',provenance['resources_version'],'运行方式: 离线；NN→NPU，分词/图像处理/绘图→CPU')
'''
END='''assert list(output.iterdir()), '应生成个人实验结果'
save_json('config.json',cfg)
save_json(output/'experiment-record.json',{'config':cfg,'outputs':sorted(p.name for p in output.iterdir()),'recorded_at':time.strftime('%Y-%m-%d %H:%M:%S')})
print('结果目录:',output)
display(FileLink(str(output/'experiment-record.json')))
print('请点击平台“保存实验”。结束实验后文件保留；再次进入时重新运行加载单元格即可恢复参数和文件，内存变量不跨断电恢复。')
'''

lesson('mm-transformer','Transformer 注意力机制与位置编码',
 ['理解 Q、K、V、缩放点积与因果遮罩','在 NPU 上计算多头注意力并与 NumPy 对照','比较输入顺序、位置编码和注意力分布'],[
 section('准备与输入','这里用固定随机种子的微型教学参数解释注意力，不声称是已训练的语言模型。实际中文分类使用下一项的预训练模型。',BOOT+'''
cfg=config({'tokens':['I','study','AI','today'],'d_model':16,'heads':2,'seed':42,'device':'npu:0'})
assert cfg['d_model']%cfg['heads']==0
tokens=cfg['tokens'];assert len(tokens)>=2
output=output_folder('attention')
'''),
 section('词向量与位置编码','位置 p 和维度 i 组成 sin/cos 编码。修改句子的词序，比较有无位置编码时的变化。图中使用英文 token，便于观察每一列。','''
rng=np.random.default_rng(cfg['seed']);n=len(tokens);d=cfg['d_model'];h=cfg['heads']
vocabulary={token:rng.normal(0,.2,d).astype(np.float32) for token in sorted(set(tokens))}
embedding=np.stack([vocabulary[token] for token in tokens])
pos=np.arange(n)[:,None];freq=np.exp(np.arange(0,d,2)*(-np.log(10000)/d))
pe=np.zeros((n,d),np.float32);pe[:,0::2]=np.sin(pos*freq);pe[:,1::2]=np.cos(pos*freq[:pe[:,1::2].shape[1]])
x=embedding+pe
fig,axes=plt.subplots(1,2,figsize=(10,3));axes[0].imshow(embedding,aspect='auto');axes[0].set_title('Token embedding');axes[1].imshow(pe,aspect='auto');axes[1].set_title('Position encoding');fig.tight_layout();fig.savefig(output/'position.png');plt.show()
assert not np.allclose(x[0],x[1])
'''),
 section('NPU 多头注意力与 NumPy 对照','注意力矩阵最后一维之和应为 1。先运行无因果遮罩的 Encoder 注意力，再比较只允许看见前文的 Decoder 因果遮罩。CPU 只计算独立参考值。','''
from lab_multimodal import setup,attention,sync
torch=setup(cfg['device']);weights=[rng.normal(0,.2,(d,d)).astype(np.float32) for _ in range(3)]
q,k,v=[x@w for w in weights]
dtype=torch.float16
input_npu=torch.from_numpy(x[None]).to(cfg['device'],dtype=dtype)
tensors=[input_npu@torch.from_numpy(w).to(cfg['device'],dtype=dtype) for w in weights]
assert all(str(t.device)=='npu:0' for t in tensors)
with torch.no_grad():result,prob=attention(*tensors,h)
sync(cfg['device']);assert str(result.device)=='npu:0'
p=prob.float().cpu().numpy()[0]
qh=q.reshape(n,h,d//h).transpose(1,0,2);kh=k.reshape(n,h,d//h).transpose(1,2,0)
score=qh@kh/np.sqrt(d//h);ref=np.exp(score-score.max(-1,keepdims=True));ref/=ref.sum(-1,keepdims=True)
assert np.allclose(p,ref,atol=.004) and np.allclose(p.sum(-1),1,atol=.003)
fig,axes=plt.subplots(1,h,figsize=(5*h,4),squeeze=False)
for head in range(h):
    axes[0,head].imshow(p[head],vmin=0,vmax=1);axes[0,head].set_xticks(range(n),tokens,rotation=40);axes[0,head].set_yticks(range(n),tokens);axes[0,head].set_title('Head '+str(head))
fig.tight_layout();fig.savefig(output/'attention.png');plt.show()
save_json(output/'attention.json',{'device':str(result.device),'max_abs_error':float(abs(p-ref).max()),'tokens':tokens,'heads':p.tolist()})
print('输出设备:',result.device,'与 NumPy 最大差异:',float(abs(p-ref).max()))
'''),
 section('因果遮罩与参数比较','上三角设置为极小值后，未来位置的权重应接近 0。不要把注意力热力图直接解释为模型的因果解释。','''
mask=np.triu(np.full((n,n),-10000,np.float32),1)[None,None]
with torch.no_grad():causal,causal_prob=attention(*tensors,h,torch.from_numpy(mask).to(cfg['device'],dtype=dtype))
cp=causal_prob.float().cpu().numpy()[0]
assert np.max(np.triu(cp,1))<.001
np.savez(output/'arrays.npz',embedding=embedding,position=pe,attention=p,causal=cp)
plt.figure(figsize=(5,4));plt.imshow(cp[0],vmin=0,vmax=1);plt.title('Causal attention, head 0');plt.colorbar();plt.tight_layout();plt.savefig(output/'causal.png');plt.show()
''')],
 '把 token 顺序倒过来，分别保留和移除位置编码；计算注意力熵，说明哪个头更集中。不要把固定随机参数的输出当作语言理解结果。',
 '''entropy=-(p*np.log(np.clip(p,1e-8,1))).sum(-1).mean(-1)
assert entropy.shape==(h,) and np.all(entropy>=0)
def cpu_attention_first_head(values):
    qq,kk=[(values@w).reshape(n,h,d//h)[:,0,:] for w in weights[:2]]
    scores=qq@kk.T/np.sqrt(d//h);exp=np.exp(scores-scores.max(-1,keepdims=True))
    return exp/exp.sum(-1,keepdims=True)
order=np.arange(n)[::-1]
without_position=cpu_attention_first_head(embedding)
reversed_without=cpu_attention_first_head(embedding[order])[order][:,order]
reversed_with=cpu_attention_first_head(embedding[order]+pe)[order][:,order]
assert np.allclose(without_position,reversed_without,atol=1e-6)
position_effect=float(abs(cpu_attention_first_head(embedding+pe)-reversed_with).max())
save_json(output/'entropy.json',{'mean_entropy_per_head':entropy.tolist(),'reorder_without_position_error':float(abs(without_position-reversed_without).max()),'reorder_with_position_difference':position_effect})
print('每个头的平均熵:',entropy)
print('重新排列后，无位置编码的注意力等变；加入位置编码后的差异:',position_effect)
'''+END,'https://arxiv.org/abs/1706.03762')

lesson('mm-text-classify','Transformer 中文情感分类与评估',
 ['使用真实中文微调分类权重','比较文本、截断长度与分类概率','输出准确率、混淆矩阵和逐条预测'],[
 section('准备测试集与配置','采用 IDEA-CCNL 二郎神 RoBERTa 110M 情感分类权重。六条自编教学句子用于检查流程，不能代替独立测试集。标签 0=Negative，1=Positive。',BOOT+'''
cfg=config({'device':'npu:0','max_length':64,'texts':['这部电影很好看，我非常喜欢。','服务太差了，非常失望！','产品质量很好，值得推荐。','收到的商品坏了，体验很糟糕。','今天非常开心，感谢大家的帮助。','太难用了，再也不会购买。'],'labels':[1,0,1,0,1,0]})
assert len(cfg['texts'])==len(cfg['labels'])
output=output_folder('sentiment')
'''),
 section('分词、截断与实际 NPU 推理','中文分词在 CPU；完整 Embedding、12 层 Transformer 和分类头在 NPU。适配采用等价的连续 MatMul，保留原始权重。禁止静默切换到 CPU。','''
from lab_multimodal import TextEngine
engine=TextEngine('sentiment',cfg['device'])
for text in cfg['texts'][:2]:print(text,'→',engine.tokenizer.tokenize(text))
logits=engine.encode(cfg['texts'],max_length=cfg['max_length'])
assert engine.last_device=='npu:0'
z=np.exp(logits-logits.max(1,keepdims=True));prob=z/z.sum(1,keepdims=True);pred=prob.argmax(1)
rows=[{'text':t,'truth':int(y),'prediction':int(p),'positive_probability':float(s[1])} for t,y,p,s in zip(cfg['texts'],cfg['labels'],pred,prob)]
for row in rows:print(row)
save_json(output/'predictions.json',rows)
print('设备:',engine.last_device,'本次批量推理(ms):',engine.last_ms)
'''),
 section('混淆矩阵与误判分析','横轴为预测，纵轴为真实标签。类别概率表示模型输出的相对偏好，不能保证经过置信度校准。改写一句带否定词或反讽的话，观察误判。','''
from sklearn.metrics import accuracy_score,confusion_matrix,classification_report
matrix=confusion_matrix(cfg['labels'],pred,labels=[0,1]);accuracy=float(accuracy_score(cfg['labels'],pred))
print(classification_report(cfg['labels'],pred,labels=[0,1],target_names=['Negative','Positive'],zero_division=0))
plt.figure(figsize=(5,4));plt.imshow(matrix,cmap='Blues');plt.xticks([0,1],['Negative','Positive']);plt.yticks([0,1],['Negative','Positive']);plt.xlabel('Prediction');plt.ylabel('Truth')
for i in range(2):
    for j in range(2):plt.text(j,i,str(matrix[i,j]),ha='center')
plt.title(f'Teaching set accuracy={accuracy:.3f}');plt.savefig(output/'confusion.png');plt.show()
save_json(output/'metrics.json',{'accuracy':accuracy,'count':len(pred),'confusion_matrix':matrix.tolist(),'device':engine.last_device,'batch_ms':engine.last_ms,'scope':'six authored teaching sentences, not benchmark'})
'''),
 section('CPU 原始实现精度对照','独立加载原始 Hugging Face 模型，在 CPU 上只做参考计算。NPU 为 FP16，允许小的数值差异，但预测类别应一致。','''
reference=engine.reference(cfg['texts'],cfg['max_length'])
diff=float(np.max(abs(logits-reference)))
assert np.allclose(logits,reference,atol=.05,rtol=.03)
assert (reference.argmax(1)==pred).all()
print('与原始 CPU 参考最大差异:',diff)
save_json(output/'precision.json',{'max_abs_error':diff,'same_predictions':True,'npu_device':engine.last_device})
''')],
 '加入至少两条双重否定句和两条反讽句，人工标注真实标签后比较误判；将 max_length 改为 16，观察截断是否改变结论。',
 '''short=engine.encode(cfg['texts'],max_length=16)
comparison=[{'text':t,'normal':int(a),'length16':int(b)} for t,a,b in zip(cfg['texts'],pred,short.argmax(1))]
save_json(output/'truncation-comparison.json',comparison)
print(comparison)
'''+END,'https://huggingface.co/IDEA-CCNL/Erlangshen-Roberta-110M-Sentiment',60)

lesson('mm-semantic','Transformer 语义匹配与文本检索',
 ['用多语言预训练模型生成句向量','比较关键词 TF-IDF 和语义检索','计算余弦相似度与教学集 Recall@K'],[
 section('配置与小型知识库','采用 paraphrase-multilingual-MiniLM-L12-v2：12 层多语言预训练句向量模型，按 attention mask 均值池化后归一化。知识库为自编平台使用说明。',BOOT+'''
cfg=config({'device':'npu:0','query':'断电以后还可以继续做吗？','top_k':3,'documents':['点击保存实验后，代码和结果会写入硬盘。','重新启动设备并登录原账号，可以继续使用上次保存的实验文件。','结束实验释放内存和 NPU，但保留个人项目文件。','交通目标检测可以识别车辆，跟踪算法为车辆分配 ID。','CLIP 可以将图片和文本映射到相同的向量空间。','今天天气晴朗，适合到户外散步。']})
output=output_folder('semantic')
'''),
 section('NPU 句向量与相似度排名','分词和排序使用 CPU，Transformer 的完整前向与均值池化在 NPU。模型能处理中文，同义表达的排序可能优于字面关键词。','''
from lab_multimodal import TextEngine,ranked
engine=TextEngine('sentence',cfg['device']);docs=cfg['documents']
vectors=engine.encode(docs);query=engine.encode([cfg['query']])[0]
assert vectors.shape==(len(docs),384) and engine.last_device=='npu:0'
semantic=ranked(query,docs,vectors,cfg['top_k'])
for row in semantic:print(row)
np.save(output/'document-vectors.npy',vectors);save_json(output/'semantic-results.json',semantic)
'''),
 section('关键词基线与相似度图','中文基线使用字符 n-gram TF-IDF，无需外部分词服务。余弦相似度不是分类概率，也不能直接解释为正确率。','''
from sklearn.feature_extraction.text import TfidfVectorizer
tfidf=TfidfVectorizer(analyzer='char',ngram_range=(1,2));lex=tfidf.fit_transform(docs)
scores=(tfidf.transform([cfg['query']])@lex.T).toarray()[0];order=np.argsort(-scores)[:cfg['top_k']]
baseline=[{'item':docs[i],'score':float(scores[i])} for i in order]
save_json(output/'keyword-results.json',baseline)
print('语义检索:',semantic,'\\n关键词检索:',baseline)
plt.figure(figsize=(9,4));plt.bar(np.arange(len(docs))-.2,query@vectors.T,.4,label='Semantic');plt.bar(np.arange(len(docs))+.2,scores,.4,label='TF-IDF');plt.xlabel('Document index');plt.legend();plt.tight_layout();plt.savefig(output/'comparison.png');plt.show()
'''),
 section('人工标注查询与检索评估','三条自编查询给出相关文档索引，计算 Recall@1/3。这里只展示指标计算，样本太小不能代表真实检索质量。','''
test_queries=['如何把代码存起来？','重开机后能找回之前的东西吗？','做完后怎么让其他人用加速器？'];relevant=[{0},{1},{2}]
qv=engine.encode(test_queries);ranking=np.argsort(-(qv@vectors.T),axis=1)
recalls={str(k):float(np.mean([len(set(row[:k])&gold)/len(gold) for row,gold in zip(ranking,relevant)])) for k in [1,3]}
save_json(output/'retrieval-metrics.json',{'recall_at_k':recalls,'queries':test_queries,'relevant':[sorted(x) for x in relevant],'device':engine.last_device})
print('教学集 Recall@K:',recalls)
''')],
 '加入含相同关键词但含义相反的文档，比较两种排序；再增加 5 条有人工相关性标注的查询，重新计算 Recall@K。',
 '''reference=engine.reference([cfg['query']])[0]
assert np.allclose(query,reference,atol=.02,rtol=.06)
save_json(output/'precision.json',{'max_abs_error':float(abs(query-reference).max()),'normalized':bool(np.isclose(np.linalg.norm(query),1,atol=.002))})
'''+END,'https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2',60)

lesson('mm-clip-classify','CLIP 图文匹配与零样本图像分类',
 ['运行真实 CLIP 图像编码器和文本编码器','比较英语提示词与零样本类别','观察相似度、softmax 和 CPU 参考误差'],[
 section('图片与提示词','采用 LAION OpenCLIP ViT-B/32 英语模型。课堂说明使用中文，类别描述使用英语；不把它宣传为中文 CLIP。图库包含原始样例，未预先计算或伪造模型输出。',BOOT+'''
cfg=config({'device':'npu:0','image':'burger.jpg','prompts':['a photo of a hamburger','a photo of football players','a photo of a city bus','a photo of boats on water','a photo of cars on a road']})
output=output_folder('clip-classify');image=ASSETS/'data/gallery'/cfg['image'];assert image.is_file()
display(Image(filename=str(image),width=420))
'''),
 section('双编码器实际 NPU 推理','图像先缩放、中心裁剪并归一化；文本经 BPE 分词。图像和文本 Transformer 的完整前向均在 NPU。归一化后用点积计算余弦相似度。','''
from lab_multimodal import ClipEngine,sync
engine=ClipEngine(cfg['device']);sync(cfg['device']);started=time.perf_counter()
iv=engine.images([image]);tv=engine.texts(cfg['prompts']);sync(cfg['device'])
elapsed=time.perf_counter()-started
assert set(engine.last_devices)=={'npu:0'}
similarity=(iv@tv.T)[0];scale=float(engine.model.logit_scale.exp().float().cpu())
scaled=similarity*scale;soft=np.exp(scaled-scaled.max());soft/=soft.sum()
rows=[{'prompt':p,'cosine_similarity':float(s),'relative_probability':float(c)} for p,s,c in zip(cfg['prompts'],similarity,soft)]
for i in np.argsort(-similarity):print(rows[i])
save_json(output/'predictions.json',rows)
print('编码输出设备:',engine.last_devices,'本次双编码耗时(s):',elapsed)
'''),
 section('可视化与提示词对照','softmax 依赖候选类别集合，增加候选类别会改变它。它不是经过校准的图像真实概率；先看相似度排序，再分析改写提示词的影响。','''
plt.figure(figsize=(9,4));plt.barh(range(len(similarity)),similarity);plt.yticks(range(len(similarity)),cfg['prompts']);plt.xlabel('Cosine similarity');plt.tight_layout();plt.savefig(output/'similarity.png');plt.show()
alternative=['hamburger','football','bus','boats','cars'];alt=engine.texts(alternative)
save_json(output/'prompt-comparison.json',{'full_prompts':cfg['prompts'],'full_scores':similarity.tolist(),'short_prompts':alternative,'short_scores':(iv@alt.T)[0].tolist()})
'''),
 section('原始 CPU 双编码器对照','独立加载原始 Hugging Face CLIP，在 CPU 计算参考向量。对比完整向量，确认 Ascend 适配保留模型行为。','''
ri,rt=engine.reference([image],cfg['prompts'])
assert np.allclose(iv,ri,atol=.015,rtol=.05) and np.allclose(tv,rt,atol=.015,rtol=.05)
save_json(output/'precision.json',{'image_max_abs_error':float(abs(iv-ri).max()),'text_max_abs_error':float(abs(tv-rt).max()),'devices':engine.last_devices})
''')],
 '选择其他图片并自定至少四个英语候选类别；增加一个含义近似的类别，说明相似度和相对概率发生了什么变化。',
 '''assert np.isclose(soft.sum(),1) and np.all(soft>=0)
np.savez(output/'embeddings.npz',image=iv,text=tv)
save_json(output/'metrics.json',{'device':'npu:0','dual_encoder_seconds':elapsed,'top_prompt':cfg['prompts'][int(similarity.argmax())],'model':'LAION CLIP ViT-B/32 English'})
'''+END,'https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K',60)

lesson('mm-clip-retrieval','CLIP 以文搜图与以图搜图',
 ['建立真实图片特征索引','实现文本→图片和图片→图片检索','保存向量、检索参数与结果，恢复后重新加载'],[
 section('准备图库与查询','五张真实样例构成微型图库，适合检查检索流程。图片来自随板样例与 Ultralytics 公开资源，来源见只读 provenance.json。',BOOT+'''
cfg=config({'device':'npu:0','query':'a photo of a hamburger','query_image':'bus.jpg','top_k':3})
output=output_folder('clip-retrieval')
from lab_multimodal import gallery,ClipEngine,ranked
paths=gallery();assert len(paths)>=5
print('图库:',[p.name for p in paths])
'''),
 section('建立图像特征索引','逐张编码控制峰值内存。向量索引是学生的输出文件，原图与权重共享只读。生成后可直接加载索引，不必每次重算。','''
engine=ClipEngine(cfg['device']);started=time.perf_counter()
vectors=np.concatenate([engine.images([p]) for p in paths],axis=0)
assert vectors.shape==(len(paths),512) and set(engine.last_devices)=={'npu:0'}
names=[p.name for p in paths];np.save(output/'image-index.npy',vectors);save_json(output/'image-names.json',names)
print('建索引耗时(s):',time.perf_counter()-started)
assert np.allclose(np.linalg.norm(vectors,axis=1),1,atol=.003)
'''),
 section('以文搜图','文本编码器在 NPU 产生查询向量，CPU 计算余弦排名。选择对应图片可查看 FileLink，不依赖任何云端推理接口。','''
q=engine.texts([cfg['query']])[0];text_results=ranked(q,names,vectors,cfg['top_k'])
for row in text_results:
    print(row);display(Image(filename=str(ASSETS/'data/gallery'/row['item']),width=230))
save_json(output/'text-to-image.json',text_results)
'''),
 section('以图搜图与恢复索引','查询图片可能也在图库中；分别显示包含自身与排除自身的排名，避免把自身检索当作模型准确率。断电后重新加载 NPY 和 JSON 即可恢复索引。','''
query_path=ASSETS/'data/gallery'/cfg['query_image'];qim=engine.images([query_path])[0]
restored=np.load(output/'image-index.npy');restored_names=json.loads((output/'image-names.json').read_text(encoding='utf-8'))
assert np.array_equal(vectors,restored) and restored_names==names
all_results=ranked(qim,names,restored,len(names));others=[row for row in all_results if row['item']!=query_path.name][:cfg['top_k']]
assert all_results[0]['item']==query_path.name
print('包含自身:',all_results,'\\n排除自身:',others)
save_json(output/'image-to-image.json',{'including_self':all_results,'excluding_self':others})
''')],
 '将查询改为 a photo of boats on water；再上传一张图片到个人工作区作为图像查询，比较排除自身后的结果，解释小图库的局限。',
 '''scores=q@vectors.T
plt.figure(figsize=(8,4));plt.bar(range(len(names)),scores);plt.xticks(range(len(names)),names,rotation=35);plt.ylabel('Cosine similarity');plt.tight_layout();plt.savefig(output/'text-retrieval.png');plt.show()
save_json(output/'metrics.json',{'device':'npu:0','images':len(paths),'top_text_match':text_results[0],'self_match':all_results[0]})
'''+END,'https://huggingface.co/docs/transformers/model_doc/clip',60)

TRAFFIC_TOPICS=[
 ('mm-traffic-detect','交通视频流目标检测','detection',
  ['使用真实道路视频进行车辆检测','比较置信度阈值与检测数量','区分输入帧率、模型延迟与处理吞吐'],
  '检测框表示当前帧预测，不能直接累加成车流量。COCO 车辆类别：car=2、motorcycle=3、bus=5、truck=7；可添加 person=0 对比。',
  '将 confidence 从 0.35 改为 0.6，逐帧比较同一段视频的检测数量。增加 person 类别观察行人。'),
 ('mm-traffic-track','交通多目标跟踪与轨迹绘制','tracking',
  ['为车辆分配连续 ID','用 IoU、运动预测和关联阈值处理短暂遮挡','分析 ID 跳变、漏检和轨迹稳定性'],
  '采用透明的教学跟踪器：匈牙利匹配、IoU/中心距离门限、短时线性运动预测。它不是 ByteTrack，也不提供跨长时遮挡重识别保证。',
  '分别设置 max_age_seconds=0.2 与 1.0，统计每帧 ID 和总 ID 数量；观察遮挡处是否出现 ID 切换。'),
 ('mm-traffic-count','交通双向过线计数与流量报表','counting',
  ['设置归一化计数线与抖动死区','按 ID 分别记录两个方向的首次过线','区分累计过线数量与当前画面车辆数'],
  '对同一 ID 的每个方向最多计数一次。只有轨迹穿过有限长度计数线才计入；在线外侧延长线穿过不算。ID 断裂仍可能重复计数，因此需要人工核查。',
  '把线从 y=0.55 移到 y=0.7，并调节 deadband_px；人工标注 5.6 秒片段的过线目标，对比误差与原因。'),
 ('mm-traffic-events','交通区域占用与事件规则分析','events',
  ['自定义 ROI 并统计当前区域占用','根据轨迹生成停留、拥堵、逆向候选事件','分析规则阈值与误报，保存事件时间线'],
  'ROI 统计只含当前帧可见目标，不把短时丢失轨迹当成仍在区域。停车、拥堵和逆向为像素轨迹规则的候选事件，没有标定米/秒，也不作为交通违法认定。',
  '改变 ROI、stationary_seconds 和 expected_direction；对比移动摄像头、遮挡和低帧率可能产生的误报。')]

for key,title,mode,goals,theory,exercise in TRAFFIC_TOPICS:
    lesson(key,title,goals,[
      section('视频、参数与原理',theory+' 本地样例为真实街道双向车辆视频，168 帧，约 5.6 秒，缩放为 360×640。不是生成的视频，也未预先叠加检测框。',BOOT+'''
from traffic_lab import DEFAULTS,run_video,LiveController
cfg=config(dict(DEFAULTS))
MODE='''+repr(mode)+'''
output=None
print('实验模式:',MODE,'配置:',cfg)
print('视频来源:',provenance['traffic'])
'''),
      section('NPU 检测与视频处理','YOLOv5s v6.0 官方预训练权重的神经网络前向在 NPU，逐个卷积层检查输出设备；OpenCV、NMS、关联与规则在 CPU。两次预热单独记录。默认处理 30 帧、每 3 个输入帧取 1 帧；修改后可处理全部 168 帧。','''
output,summary=run_video(cfg,MODE,progress=lambda n,p:print('已处理',n,'帧',end='; '))
assert summary['device']=='npu:0' and summary['frames']>0 and summary['error'] is None
print('\\n实际测量:',json.dumps(summary,ensure_ascii=False,indent=2))
display(Image(filename=str(output/'original.jpg'),width=280))
display(Image(filename=str(output/'preview.jpg'),width=280))
display(FileLink(str(output/'annotated.avi')))
'''),
      section('逐帧数据与指标','输入 source_fps 来自视频元数据；processing_fps 为已取样帧的计算吞吐，含预处理、推理、跟踪与画面绘制，不含模型加载、预热和磁盘保存。它不代表全视频实时 FPS；报告中保留 stride。','''
import pandas as pd
timeline=pd.read_csv(output/'timeline.csv');display(timeline.head())
frames=json.loads((output/'frames.json').read_text(encoding='utf-8'))
detections=json.loads((output/'detections.json').read_text(encoding='utf-8'))
fig,axes=plt.subplots(2,1,figsize=(9,6),sharex=True)
axes[0].plot(timeline.time_s,timeline.occupancy,label='Current ROI occupancy')
axes[0].plot(timeline.time_s,timeline.negative_to_positive,label='Negative to positive (cumulative)')
axes[0].plot(timeline.time_s,timeline.positive_to_negative,label='Positive to negative (cumulative)');axes[0].legend()
axes[1].plot(timeline.time_s,timeline.nn_ms,label='NN ms');axes[1].plot(timeline.time_s,timeline.processing_ms,label='Processing ms');axes[1].legend();axes[1].set_xlabel('Source time (s)')
fig.tight_layout();fig.savefig(output/'timeline.png');plt.show()
assert len(frames)==len(timeline)==summary['frames']
print('车辆框总数（不能解释为独立车辆数）:',len(detections))
'''),
      section('可选局域网 RTSP 与开始／停止','先完成本地视频实验。接摄像头时把 cfg["source"] 改成可访问的 rtsp:// 地址，再保存配置。下方只显示按钮，不自动启动；开始后单独进程处理，停止按钮结束进程。读取超时 3 秒，最多 3 次重连，保留有限帧预算；不自动创建无限缓存。断电后配置和已写文件保留，视频流需重新连接。','''
# 示例（按实际摄像头地址修改，避免把账号密码写入公开报告）：
# cfg['source']='rtsp://192.168.1.100:554/stream1'
save_json('config.json',cfg)
controller=LiveController(cfg,MODE)
controller.widgets()
# 停止也可执行：controller.stop()
''')],exercise,
      '''# 比较本次实验的检测、ID 与累计计数。参数修改后重新运行，使用新输出目录，避免覆盖原结果。
seen_ids=sorted({t['id'] for frame in frames for t in frame['tracks']})
events=json.loads((output/'events.json').read_text(encoding='utf-8'))
save_json(output/'analysis.json',{'unique_observed_ids':seen_ids,'detections':len(detections),'crossings':summary['counts'],'candidate_events':events,'stride':cfg['stride'],'warning':'IDs are tracker estimates; no ground-truth accuracy claimed'})
print('总 ID:',len(seen_ids),'过线:',summary['counts'],'候选事件:',events)
'''+END,'https://github.com/ultralytics/yolov5/tree/v6.0',60)

def generate(destination):
    dest=pathlib.Path(destination);dest.mkdir(parents=True,exist_ok=True)
    for item in LESSONS:
        folder=dest/item['key'];folder.mkdir(parents=True,exist_ok=True);cells=[]
        def md(value):cells.append(dict(cell_type='markdown',id=uuid.uuid4().hex[:8],metadata={},source=value.splitlines(True)))
        def code(value):
            compile(value,item['key'],'exec')
            cells.append(dict(cell_type='code',id=uuid.uuid4().hex[:8],metadata={},source=value.splitlines(True),execution_count=None,outputs=[]))
        md('# '+item['title']+'\n\n**学习目标**\n\n'+'\n'.join('- '+g for g in item['goals'])+f"\n\n建议用时 {item['minutes']} 分钟。计算后端：{item['backend']}。所有权重、依赖和样例已预置，运行时无需联网下载。\n\n从上到下运行 Notebook；修改的配置写入个人 config.json，结果按运行时间写入 outputs/。只读资源位于 /opt/lab-assets/multimodal，不能在其中保存个人文件。")
        for index,(title,explanation,program) in enumerate(item['sections'],1):md(f'## {index}. {title}\n\n{explanation}');code(program)
        md('## 课堂练习与参考自检\n\n'+item['exercise']+'\n\n先在下方空白单元格完成练习，再运行参考自检。');code('# 在这里填写你的实验代码与观察结果。\n');code(item['solution'])
        md('## 实验报告与保存\n\n记录输入、参数、结果、处理设备、耗时、一次失败案例及解释。交通实验须注明取样步长与计时范围；候选事件可能为零，不制造不存在的事件。\n\n点击平台“保存实验”后再结束，已写文件与 Notebook 会真正落盘。重新登录原账号进入同一实验即可继续；跨断电恢复的是文件与配置，内存变量需重新运行加载。\n\n[模型／原理资料]('+item['source']+')。完整资源出处、哈希与许可证说明见共享目录 provenance.json、download-manifest.json 及各模型 README。')
        nb=dict(cells=cells,metadata=dict(kernelspec=dict(name='python3',display_name='Python 3.9 开发环境',language='python'),language_info=dict(name='python',version='3.9')),nbformat=4,nbformat_minor=5)
        (folder/'main.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1),encoding='utf-8')
        (folder/'lesson.py').write_text('\n\n'.join(''.join(c['source']) for c in cells if c['cell_type']=='code'),encoding='utf-8')
        (folder/'README.md').write_text('# '+item['title']+'\n\n从 main.ipynb 按序运行。配置和结果在个人工作区，共享权重只读。\n',encoding='utf-8')
    manifest=[{k:v for k,v in item.items() if k not in ['sections','exercise','solution']} for item in LESSONS]
    (dest/'课程目录.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest

if __name__=='__main__':
    import sys
    destination=sys.argv[1] if len(sys.argv)>1 else pathlib.Path(__file__).parent/'multimodal-work/lessons'
    print('Generated',len(generate(destination)),'lessons')
