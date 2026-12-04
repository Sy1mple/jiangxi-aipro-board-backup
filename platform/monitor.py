"""Bounded read-only device collection; never fabricate unavailable metrics."""
import json, os, pathlib, re, socket, subprocess, threading, time
from alarms import AlarmCenter
from hardware_info import collect as collect_hardware

GIB = 1024 ** 3

def run(args, timeout=10):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip()[:600])
    return p.stdout.strip()

def meminfo():
    d = {}
    for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
        k, v = line.split(':', 1)
        d[k] = int(v.split()[0]) * 1024
    return d

class Monitor:
    def __init__(self):
        self.data = {}; self.lock = threading.Lock(); self.previous = None; self.npu_busy_started=None
        self.alarm_center=AlarmCenter(os.environ.get('EDGE_LAB_DATA','/data/edge-lab-platform'))
        self.sample()

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def sample(self):
        m = meminfo()
        vals = list(map(int, pathlib.Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
        total, idle = sum(vals), vals[3] + vals[4]
        cpu = None
        if self.previous and total > self.previous[0]:
            cpu = round(100 * (1 - (idle-self.previous[1])/(total-self.previous[0])), 1)
        self.previous = total, idle
        d = dict(cpu_percent=cpu, memory_total=m['MemTotal'], memory_used=m['MemTotal']-m['MemAvailable'],
                 memory_available=m['MemAvailable'], hostname=socket.gethostname(), uptime=float(pathlib.Path('/proc/uptime').read_text().split()[0]),
                 cores=os.cpu_count(), sampled_at=time.time(), model='Orange Pi AIpro 20T', npu_vendor='华为昇腾', nominal_tops=20,
                 npu_percent=None,npu_memory_used=None,npu_memory_total=None,npu_memory_free=None,npu_busy_seconds=0,
                 temperature=None, npu_health='Unknown', alarms=[], npu_error=None)
        try:
            raw = run(['npu-smi','info'])
            version=re.search(r'Version:\s*([\w.\-]+)',raw)
            d['driver_version']=version.group(1) if version else None
            lines = raw.splitlines()
            for i, line in enumerate(lines):
                if re.search(r'\b310B\d?\b', line):
                    parts = line.split('|')
                    head = parts[1].split(); values = parts[3].split()
                    d['npu_model'] = head[-1]; d['npu_health'] = parts[2].strip()
                    d['temperature'] = float(values[1])
                    following = lines[i+1].split('|')[3].split()
                    d['npu_percent'] = float(following[0])
                    memory=re.search(r'(\d+)\s*/\s*(\d+)',lines[i+1].split('|')[3])
                    if memory:
                        d['npu_memory_used']=int(memory.group(1))*1024**2;d['npu_memory_total']=int(memory.group(2))*1024**2
                        d['npu_memory_free']=max(0,d['npu_memory_total']-d['npu_memory_used'])
                    break
            health = run(['npu-smi','info','-t','health','-i','0','-c','0'])
            codes = re.findall(r'\b[0-9A-F]{8}\b', health)
            descriptions = re.findall(r'(?:Error Information\s*:|^\s*:)\s*(.+)', health, re.M)
            d['alarms'] = [dict(id=code, level=None, source='NPU 驱动', message=descriptions[i] if i<len(descriptions) else '驱动故障码 '+code) for i,code in enumerate(dict.fromkeys(codes))]
        except Exception as e: d['npu_error'] = str(e)
        if d['npu_percent'] is not None and d['npu_percent']>=95:
            if self.npu_busy_started is None:self.npu_busy_started=time.monotonic()
            d['npu_busy_seconds']=time.monotonic()-self.npu_busy_started
        else:self.npu_busy_started=None
        try:
            ips = json.loads(run(['ip','-j','-4','address']))
            d['interfaces'] = [dict(name=x['ifname'], state=x['operstate'], addresses=[a['local']+'/'+str(a['prefixlen']) for a in x.get('addr_info',[])]) for x in ips if x['ifname'] not in ('lo','docker0') and not x['ifname'].startswith('veth')]
        except Exception: d['interfaces'] = []
        try:
            release = dict(line.split('=',1) for line in pathlib.Path('/etc/os-release').read_text().splitlines() if '=' in line)
            d['os'] = release.get('PRETTY_NAME','').strip('"')
            d['cpu_info'] = self.data.get('cpu_info') or json.loads(run(['lscpu','-J']))['lscpu']
        except Exception: pass
        hardware=self.data.get('hardware_info',{})
        if time.time()-hardware.get('collected_at',0)>=60:
            hardware=collect_hardware(run)
        d['hardware_info']=hardware
        for key in ['cpu_vendor','cpu_model','cpu_description','npu_chip_version','npu_ddr_total','npu_ddr_available','memory_physical_total','memory_type','shared_memory']:
            d[key]=hardware.get(key)
        d['versions'] = dict(self.data.get('versions',{}))
        for p in ['/usr/local/Ascend/firmware/version.info','/usr/local/Ascend/driver/version.info','/etc/ascend_install.info','/etc/ascend_driver_install.info']:
            if pathlib.Path(p).is_file():
                text = pathlib.Path(p).read_text(errors='replace')
                d['versions'][p.split('/')[-2]+'/'+p.split('/')[-1]] = '\n'.join(s for s in text.splitlines() if any(k in s.lower() for k in ['version','driver','firmware']))[:1000]
        if d.get('driver_version'):d['versions']['NPU 驱动']=d['driver_version']
        cfg=pathlib.Path('/usr/local/Ascend/ascend-toolkit/latest/version.cfg')
        if cfg.is_file():d['versions']['CANN']='\n'.join(s for s in cfg.read_text(errors='replace').splitlines() if 'version' in s.lower())[:16384]
        stat = os.statvfs('/data'); d['disk_free'] = stat.f_bavail*stat.f_frsize
        d['alarms']=self.alarm_center.update(d['alarms'],d['temperature'],d['sampled_at'],d.get('npu_error'))
        d['alarm_summary']=self.alarm_center.snapshot()['counts']
        with self.lock: self.data = d

    def loop(self):
        while True:
            try: self.sample()
            except Exception: pass
            time.sleep(4)
