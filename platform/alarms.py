"""Persistent, deduplicated alarm lifecycle and explicitly sourced grading."""
import copy, json, math, pathlib, secrets, threading, time

RULES=json.loads(pathlib.Path(__file__).with_name('alarm_rules.json').read_text(encoding='utf-8'))
LABELS={0:'紧急',1:'严重',2:'一般',None:'待分级'}

def classify(raw, temperature=None):
    rule=RULES['rules'].get(raw['id'],{})
    level=rule.get('level')
    basis=rule.get('basis','尚无已核实的故障分级定义')
    if raw.get('vendor_severity') in (1,2,3):
        level={3:0,2:1,1:2}[raw['vendor_severity']]
        basis='驱动事件 severity 字段：'+str(raw['vendor_severity'])
    if raw['id'] in ('80E20207','PLATFORM_NPU_TEMP') and temperature is not None:
        policy=RULES['temperature_policy']
        if temperature>=policy['critical_celsius']:
            level=0;basis=f"平台温度策略：实测温度 ≥ {policy['critical_celsius']}°C"
        elif temperature>=policy['major_celsius'] and (level is None or level>1):
            level=1;basis=f"平台温度策略：实测温度 ≥ {policy['major_celsius']}°C"
    return dict(raw,level=level,level_name=LABELS[level],name=rule.get('name',raw.get('name','未识别的设备故障')),
                object=rule.get('object',raw.get('object','NPU 0')),basis=basis,reference=rule.get('reference'),
                vendor_severity=raw.get('vendor_severity'),suggestion=rule.get('suggestion','保留原始故障信息，并向设备厂家核对故障含义和等级。'))

class AlarmCenter:
    def __init__(self,base):
        self.lock=threading.RLock();self.file=pathlib.Path(base)/'alarms.json';self.last_saved=0
        if self.file.exists():
            self.state=json.loads(self.file.read_text(encoding='utf-8'))
        else:self.state={'records':[],'temperature':[],'sampled_at':None,'available':False,'error':None}

    def save(self):
        self.file.parent.mkdir(parents=True,exist_ok=True)
        temp=self.file.with_suffix('.tmp');temp.write_text(json.dumps(self.state,ensure_ascii=False),encoding='utf-8');temp.chmod(0o600);temp.replace(self.file)

    def update(self,raw,temperature,timestamp=None,error=None):
        now=time.time() if timestamp is None else timestamp
        with self.lock:
            if now==self.state.get('sampled_at'):return self.active()
            changed=False;self.state['available']=not bool(error);self.state['error']=error
            if temperature is not None and math.isfinite(float(temperature)):
                self.state['temperature'].append({'time':now,'value':temperature})
                self.state['temperature']=self.state['temperature'][-360:]
            if not error:
                current=list(raw)
                # Reuse the driver thermal event when present, avoiding double-counting.
                if temperature is not None and temperature>=RULES['temperature_policy']['major_celsius'] and not any(a['id']=='80E20207' for a in current):
                    current.append(dict(id='PLATFORM_NPU_TEMP',source='平台监测',name='NPU 温度超限',object='NPU 0',message=f'采集温度 {temperature}°C；平台门限 85°C / 95°C'))
                seen=set()
                for raw_alarm in current:
                    a=classify(raw_alarm,temperature);key=(a['id'],a.get('source','NPU 驱动'),a['object'])
                    if key in seen:continue
                    seen.add(key)
                    existing=next((r for r in self.state['records'] if r['status']=='active' and (r['code'],r['source'],r['object'])==key),None)
                    if existing is None:
                        existing=dict(uid=secrets.token_hex(8),code=a['id'],first_seen=now,status='active',recovered_at=None)
                        self.state['records'].append(existing);changed=True
                    if existing.get('level')!=a['level']:changed=True
                    existing.update({k:v for k,v in a.items() if k!='id'});existing['source']=key[1];existing['last_seen']=now
                for r in self.state['records']:
                    if r['status']=='active' and (r['code'],r['source'],r['object']) not in seen:
                        r.update(status='recovered',recovered_at=now);changed=True
                self.state['sampled_at']=now
                active=[r for r in self.state['records'] if r['status']=='active']
                history=[r for r in self.state['records'] if r['status']!='active'][-1000:]
                self.state['records']=history+active
            if changed or now-self.last_saved>=30:
                self.save();self.last_saved=now
            return self.active()

    def active(self):
        return [dict(r,id=r['code']) for r in self.state['records'] if r['status']=='active']

    def snapshot(self):
        with self.lock:
            result=copy.deepcopy(self.state)
            active=[r for r in result['records'] if r['status']=='active']
            result['counts']={name:sum(r['level']==level for r in active) for level,name in ((0,'critical'),(1,'major'),(2,'minor'),(None,'unclassified'))}
            result['counts']['total']=len(active)
            result['policy']=RULES['temperature_policy'];result['levels']={'0':'紧急','1':'严重','2':'一般'}
            result['records'].sort(key=lambda r:(r['status']!='active',r['level'] if r['level'] is not None else 3,-r['first_seen']))
            return result
