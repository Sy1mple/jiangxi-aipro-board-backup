"""Read board inventory; identify known CPUs using an explicit vendor profile."""
import os,pathlib,re,time

CPU_SPEC='https://www.hiascend.com/developer/devboard'

def fields(text):
    return dict((k.strip(),v.strip()) for line in text.splitlines() if ':' in line for k,v in [line.split(':',1)])

def collect(run):
    result={'collected_at':time.time(),'errors':{}}
    for kind in ['board','memory','product']:
        try:result[kind]=fields(run(['npu-smi','info','-t',kind,'-i','0','-c','0'],timeout=8))
        except Exception as e:result[kind]={};result['errors'][kind]=str(e)[:300]
    try:model=pathlib.Path('/proc/device-tree/model').read_bytes().rstrip(b'\0').decode()
    except OSError:model=''
    try:cpu=fields(pathlib.Path('/proc/cpuinfo').read_text())
    except OSError:cpu={}
    board=result['board'];known=bool(re.search(r'ai\s*pro\s*20t',model,re.I)) and board.get('Chip Name')=='310B1'
    result.update(board_model=model or None,cpu_vendor='华为' if known else None,
                  cpu_model='TAISHAN V200M' if known else cpu.get('model name'),
                  cpu_description=(f'{os.cpu_count()} 核 · 64 位 · AArch64 · 昇腾处理器集成 CPU' if known else None),
                  cpu_identification_source='本机板卡/芯片身份匹配昇腾官方产品规格' if known else '本机 /proc/cpuinfo',
                  cpu_spec_url=CPU_SPEC if known else None,
                  cpu_implementer=cpu.get('CPU implementer'),cpu_part=cpu.get('CPU part'),
                  cpu_revision=cpu.get('CPU revision'),npu_chip_version=board.get('Chip Version'),
                  npu_product=result['product'].get('Product Type'),shared_memory=known,
                  memory_type='LPDDR4X' if known else None)
    for key,label in [('npu_ddr_total','Total Capacity(MB)'),('npu_ddr_available','Capacity(MB)')]:
        value=result['memory'].get(label,'')
        result[key]=int(value)*1024**2 if value.isdigit() else None
    result['memory_physical_total']=result['npu_ddr_total'] if known else None
    return result
