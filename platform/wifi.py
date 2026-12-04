"""Wi-Fi scan and independently verified connection; Ethernet is left intact."""
import contextlib,json,pathlib,secrets,subprocess,sys,time
import network
from monitor import run
from scheduler import BASE
from durability import atomic_json,load_json,flush_filesystem,fsync_directory

STATE=BASE/'wifi-operation.json'
SECRET=BASE/'wifi-credentials.json'
RUNNING=('queued','connecting')
def boot_id():return pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()

@contextlib.contextmanager
def locked():
    import fcntl
    with (BASE/'wifi.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        try:yield
        finally:fcntl.flock(f,fcntl.LOCK_UN)

def columns(line):
    result=[];field='';escape=False
    for c in line:
        if escape:field+=c;escape=False
        elif c=='\\':escape=True
        elif c==':':result.append(field);field=''
        else:field+=c
    result.append(field);return result

def devices():
    return [parts[0] for line in network.nm('-t','-f','DEVICE,TYPE','device').splitlines() if len(parts:=columns(line))==2 and parts[1]=='wifi']

def access_points(device,rescan=False):
    raw=network.nm('-t','--escape','yes','-f','IN-USE,SSID,BSSID,FREQ,CHAN,SIGNAL,SECURITY','device','wifi','list','ifname',device,'--rescan','yes' if rescan else 'no',timeout=25)
    rows=[]
    for line in raw.splitlines():
        p=columns(line)
        if len(p)!=7 or not p[1]:continue
        try:frequency=int(p[3].split()[0]);signal=int(p[5])
        except ValueError:continue
        security=p[6].strip()
        kind='enterprise' if '802.1X' in security else 'sae' if ('WPA3' in security or 'SAE' in security) and 'WPA2' not in security else 'psk' if 'WPA' in security else 'open' if security in ('','--') else 'unsupported'
        rows.append(dict(ssid=p[1],bssid=p[2],frequency=frequency,band='5 GHz' if 4900<=frequency<5925 else '2.4 GHz' if frequency<2500 else str(frequency)+' MHz',channel=p[4],signal=signal,security=security or '开放网络',kind=kind,active=p[0].strip()=='*'))
    return sorted(rows,key=lambda p:(not p['active'],-p['signal'],p['ssid'],p['frequency']))

def status():
    state=load_json(STATE,{})
    if state.get('phase') in RUNNING:
        try:active=run(['systemctl','is-active','edge-lab-wifi-'+state['id']+'.service'],5)
        except Exception:active='inactive'
        if state.get('boot_id')!=boot_id() or (active!='active' and time.time()-state.get('at',0)>10):
            state.update(phase='failed',message='上次无线连接操作已中断，请重新扫描后连接');atomic_json(STATE,state)
            if SECRET.exists():SECRET.unlink();fsync_directory(BASE)
    names=devices();rows=[]
    for name in names:
        actual=network.interface(name);aps=access_points(name)
        current=next((ap for ap in aps if ap['active']),None)
        rows.append(dict(name=name,connected=actual['connected'] and bool(actual['addresses']),ssid=current['ssid'] if current else '',band=current['band'] if current else '',signal=current['signal'] if current else None,addresses=actual['addresses'],gateway=actual['gateway'],dns=actual['dns'],resolved_dns=actual['resolved_dns'],access_points=aps))
    return dict(available=bool(names),radio=network.nm('radio','wifi'),devices=rows,operation=state)

def scan(data):
    name=data.get('device') or next(iter(devices()),None)
    if name not in devices():raise ValueError('没有可用的 Wi-Fi 网卡')
    access_points(name,True)
    return status()

def connect(data):
    with locked():
        old=load_json(STATE,{})
        if old.get('phase') in RUNNING:raise ValueError('无线连接正在处理中，请稍候')
        if network.pending():raise ValueError('请先完成有线网络变更的确认')
        name=data.get('device');bssid=data.get('bssid');password=data.get('password','')
        if name not in devices():raise ValueError('没有可用的 Wi-Fi 网卡')
        if network.nm('radio','wifi')!='enabled':raise ValueError('无线开关未开启，请检查无线硬件开关')
        ap=next((ap for ap in access_points(name) if ap['bssid']==bssid),None)
        if not ap:raise ValueError('热点已不在扫描列表中，请重新扫描')
        if ap['kind'] in ('enterprise','unsupported'):raise ValueError('此热点需要企业认证或使用了暂不支持的加密方式，请选择 WPA/WPA2/WPA3 个人网络')
        if not isinstance(password,str):raise ValueError('无效的 Wi-Fi 密码')
        if ap['kind']!='open' and not (8<=len(password.encode('utf8'))<=63 or (len(password)==64 and all(c in '0123456789abcdefABCDEF' for c in password))):raise ValueError('Wi-Fi 密码应为 8–63 字节，或 64 位十六进制密钥')
        actual=network.interface(name);previous=actual['uuid'] if actual['connected'] else None
        # Prefer a usable wired gateway; otherwise outrank the disconnected USB link's stale route.
        wired_gateway=any(d.get('kind')!='wifi' and d['connected'] and d['gateway'] for d in network.read()['devices'])
        ident=secrets.token_hex(8);state=dict(id=ident,phase='queued',message='正在连接无线网络',device=name,ssid=ap['ssid'],at=time.time(),boot_id=boot_id())
        atomic_json(SECRET,dict(device=name,ssid=ap['ssid'],bssid=bssid,password=password if ap['kind']!='open' else '',security=ap['kind'],previous=previous,metric=600 if wired_gateway else 50))
        atomic_json(STATE,state)
        try:run(['systemd-run','--collect','--unit=edge-lab-wifi-'+ident,'/data/envs/py39/bin/python',str(pathlib.Path(__file__).resolve()),'worker',ident],10)
        except Exception:
            if SECRET.exists():SECRET.unlink();fsync_directory(BASE)
            state.update(phase='failed',message='无法启动无线连接任务');atomic_json(STATE,state);raise RuntimeError(state['message'])
        return state

def disconnect(data):
    with locked():
        if load_json(STATE,{}).get('phase') in RUNNING:raise ValueError('无线连接正在处理中，请稍候')
        name=data.get('device')
        if name not in devices():raise ValueError('请选择 Wi-Fi 网卡')
        actual=network.interface(name)
        if actual['connected']:
            network.nm('connection','modify',actual['uuid'],'connection.autoconnect','no')
            network.nm('--wait','10','device','disconnect',name,timeout=15)
            flush_filesystem(pathlib.Path('/etc/NetworkManager/system-connections'))
        atomic_json(STATE,dict(phase='disconnected',message='已断开 Wi-Fi；有线连接保持不变',at=time.time()))
    return status()

def worker(ident):
    with locked():
        state=load_json(STATE,{})
        if state.get('id')!=ident:return
        data=load_json(SECRET,{})
        if SECRET.exists():SECRET.unlink();fsync_directory(BASE)
        state.update(phase='connecting');atomic_json(STATE,state);uid=None
        try:
            result=subprocess.run(['/usr/bin/python3',str(pathlib.Path(__file__).with_name('wifi_nm.py'))],input=json.dumps(data),capture_output=True,text=True,timeout=15)
            if result.returncode:raise RuntimeError('profile')
            uid=json.loads(result.stdout)['uuid'];flush_filesystem(pathlib.Path('/etc/NetworkManager/system-connections'))
            network.nm('--wait','40','connection','up',uid,'ifname',data['device'],timeout=45)
            for attempt in range(10):
                actual=network.interface(data['device']);active=next((ap for ap in access_points(data['device']) if ap['active']),None)
                if actual['connected'] and actual['addresses'] and actual['uuid']==uid and active and active['ssid']==data['ssid']:break
                time.sleep(1)
            else:raise RuntimeError('verification')
            network.nm('connection','modify',uid,'connection.autoconnect','yes','connection.autoconnect-priority','100')
            flush_filesystem(pathlib.Path('/etc/NetworkManager/system-connections'))
            state.update(phase='connected',message='Wi-Fi 已连接，已取得无线 IP，并保存开机自动连接配置',uuid=uid,addresses=actual['addresses'],gateway=actual['gateway'],dns=actual['dns'],verified=True,at=time.time())
        except Exception:
            if uid:
                try:network.nm('connection','delete',uid)
                except Exception:pass
            if data.get('previous'):
                try:network.nm('--wait','20','connection','up',data['previous'],'ifname',data['device'],timeout=25)
                except Exception:pass
            state.update(phase='failed',message='Wi-Fi 连接未成功，请检查密码、信号及路由器设置。有线配置保持不变。',verified=False,at=time.time())
        finally:atomic_json(STATE,state)

if __name__=='__main__' and len(sys.argv)==3 and sys.argv[1]=='worker':worker(sys.argv[2])
