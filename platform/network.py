"""Verified NetworkManager transactions with an independent rollback watchdog."""
import copy,threading,contextlib,ipaddress,json,os,pathlib,re,secrets,subprocess,sys,time,uuid
from monitor import run
from scheduler import BASE
from durability import atomic_json,load_json,flush_filesystem,fsync_directory

FILE=BASE/'network-pending.json'
LAST=BASE/'network-last.json'
FIELDS=['ipv4.method','ipv4.addresses','ipv4.gateway','ipv4.dns','ipv4.ignore-auto-dns','ipv4.never-default']
TIMEOUT=120
DEVICE_CACHE={"time":0,"value":[]}
READ_LOCK=threading.Lock()

def nm(*args,timeout=12):return run(['nmcli',*args],timeout)
def words(text):return [s for s in re.split(r'[,|\s]+',str(text).strip()) if s]

def check_free_address(name,address):
    helptext=subprocess.run(['arping','--help'],capture_output=True,text=True,timeout=5)
    if 'Thomas Habets' in helptext.stdout+helptext.stderr:
        result=subprocess.run(['arping','-0','-r','-i',name,'-c','2','-w','3',address],capture_output=True,text=True,timeout=5)
        if result.returncode!=1 or result.stdout.strip() or result.stderr.strip():raise ValueError('地址已被使用或链路检测失败')
    else:
        run(['arping','-D','-I',name,'-c','2','-w','3',address],5)

@contextlib.contextmanager
def locked():
    import fcntl
    with (BASE/'network.lock').open('a') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        try:yield
        finally:fcntl.flock(stream,fcntl.LOCK_UN)

def pending():
    value=load_json(FILE,{})
    if not value:return None
    last=load_json(LAST,{})
    if last.get('id')==value.get('id') and last.get('status') in ('confirmed','rolled_back'):return None
    return value

def clear_pending():
    for path in [FILE,FILE.with_suffix('.json.bak')]:
        if path.exists():path.unlink()
    fsync_directory(BASE)

def interface(name):
    values={}
    for key in ['GENERAL.CONNECTION','GENERAL.CON-UUID','GENERAL.HWADDR','IP4.ADDRESS','IP4.GATEWAY','IP4.DNS']:
        try:values[key]=nm('-g',key,'device','show',name)
        except Exception:values[key]=''
    data=json.loads(run(['ip','-j','address','show','dev',name]))[0]
    addresses=[]
    for row in data.get('addr_info',[]):
        if row.get('family')!='inet':continue
        address=ipaddress.IPv4Interface(str(row['local'])+'/'+str(row['prefixlen']))
        addresses.append(dict(ip=str(address.ip),prefix=address.network.prefixlen,netmask=str(address.netmask),cidr=str(address)))
    routes=json.loads(run(['ip','-j','-4','route','show','dev',name]))
    gateways=[r['gateway'] for r in routes if r.get('dst')=='default' and r.get('gateway')]
    dns=words(values['IP4.DNS']);resolved=[];resolver_error=None
    try:resolved=words(run(['resolvectl','dns',name],8).split(':',1)[-1])
    except Exception as error:resolver_error=str(error)
    return dict(name=name,connected=data.get('operstate')=='UP',addresses=addresses,gateway=gateways[0] if gateways else '',
                dns=dns,resolved_dns=resolved,resolver_error=resolver_error,mac=values['GENERAL.HWADDR'].replace('\\:',':'),
                connection=values['GENERAL.CONNECTION'],uuid=values['GENERAL.CON-UUID'],values=values)

def public_pending(p):
    if not p:return None
    return dict(id=p['id'],device=p['device'],address=p['target']['address'],target=p['target'],phase=p.get('phase'),
                original_url=p.get('original_url',''),expires=p['expires'],remaining_seconds=max(0,int(p['expires']-time.time())),verification=p.get('verification'),error=p.get('error'))

def read():
    with READ_LOCK:
        if time.monotonic()-DEVICE_CACHE['time']<2:
            devices=copy.deepcopy(DEVICE_CACHE['value'])
        else:
            devices=[]
            for line in nm('-t','-f','DEVICE,TYPE','device').splitlines():
                parts=line.split(':')
                if len(parts)!=2 or parts[1] not in ('ethernet','wifi') or parts[0].startswith(('veth','docker','br-')):continue
                try:devices.append(dict(interface(parts[0]),kind=parts[1]))
                except Exception:continue
            devices.sort(key=lambda d:(not d['connected'],not bool(d['addresses']),d['name']))
            DEVICE_CACHE.update(time=time.monotonic(),value=copy.deepcopy(devices))
    return dict(devices=devices,pending=public_pending(pending()),last=load_json(LAST,{}),confirmation_seconds=TIMEOUT,server_time=time.time())

def normalize(data):
    try:
        if data.get('ip') is not None:
            mask=str(data.get('netmask','')).strip()
            if not mask:raise ValueError('请填写子网掩码')
            address=ipaddress.IPv4Interface(str(data['ip']).strip()+'/'+mask)
        else:
            raw=str(data.get('address','')).strip()
            if '/' not in raw:raise ValueError('请提供 IP 和子网掩码')
            address=ipaddress.IPv4Interface(raw)
    except (ipaddress.AddressValueError,ipaddress.NetmaskValueError):raise ValueError('IP 地址或子网掩码格式不正确，掩码必须连续')
    def usable(ip):return not (ip.is_loopback or ip.is_multicast or ip.is_unspecified or ip.is_reserved)
    if not usable(address.ip) or address.network.prefixlen==0:raise ValueError('无效的设备 IPv4 地址')
    if address.network.prefixlen<=30 and address.ip in (address.network.network_address,address.network.broadcast_address):raise ValueError('设备 IP 不能为网络地址或广播地址')
    gateway=str(data.get('gateway','')).strip()
    if gateway:
        try:gw=ipaddress.IPv4Address(gateway)
        except ipaddress.AddressValueError:raise ValueError('默认网关格式不正确')
        if not usable(gw) or gw not in address.network or gw==address.ip or (address.network.prefixlen<=30 and gw in (address.network.network_address,address.network.broadcast_address)):
            raise ValueError('默认网关应为同网段的独立主机地址')
        gateway=str(gw)
    dns=[]
    for value in words(data.get('dns','')):
        try:server=ipaddress.IPv4Address(value)
        except ipaddress.AddressValueError:raise ValueError('DNS 服务器请填写 IPv4 地址，多个地址用空格或逗号分隔')
        if server.is_multicast or server.is_unspecified or server.is_reserved:raise ValueError('无效的 DNS 服务器地址')
        if str(server) not in dns:dns.append(str(server))
    return dict(ip=str(address.ip),netmask=str(address.netmask),prefix=address.network.prefixlen,address=str(address),gateway=gateway,dns=dns)

def profile(uid):return {key:nm('-g',key,'connection','show',uid) for key in FIELDS}

def verify(p):
    target=p['target'];actual=interface(p['device']);stored=profile(p['uuid'])
    profile_ok=(stored['ipv4.method']=='manual' and target['address'] in words(stored['ipv4.addresses']) and
                stored['ipv4.gateway']==target['gateway'] and words(stored['ipv4.dns'])==target['dns'] and stored['ipv4.ignore-auto-dns']=='yes' and stored['ipv4.never-default']=='no')
    checks=[dict(label='持久化连接配置',ok=profile_ok),
            dict(label='实际 IP 与子网掩码',ok=target['address'] in [a['cidr'] for a in actual['addresses']]),
            dict(label='内核默认网关',ok=actual['gateway']==target['gateway']),
            dict(label='网卡 DNS 配置',ok=set(actual['dns'])==set(target['dns'])),
            dict(label='系统解析服务 DNS',ok=not actual['resolver_error'] and set(actual['resolved_dns'])==set(target['dns']))]
    return dict(ok=all(c['ok'] for c in checks),checks=checks,actual={k:actual[k] for k in ['addresses','gateway','dns','resolved_dns']},checked_at=time.time())

def unit(p,kind):return 'edge-lab-net-'+kind+'-'+p['id']
def stop_watchdog(p):
    try:run(['systemctl','stop',unit(p,'rollback')+'.timer'],10)
    except Exception:pass

def rollback_locked(p,reason='未确认，已自动恢复原配置'):
    p.update(phase='rolling_back');atomic_json(FILE,p,backup=True)
    args=['connection','modify',p['uuid']]
    for key,value in p['original'].items():args.extend([key,value])
    try:
        nm(*args);flush_filesystem(pathlib.Path('/etc/NetworkManager/system-connections'))
        nm('--wait','20','connection','up',p['uuid'],'ifname',p['device'],timeout=30)
    except Exception as error:
        p.update(phase='rollback_failed',error=str(error));atomic_json(FILE,p,backup=True)
        atomic_json(LAST,dict(id=p['id'],status='rollback_failed',message=str(error),device=p['device'],at=time.time()))
        raise
    atomic_json(LAST,dict(id=p['id'],status='rolled_back',message=reason,device=p['device'],at=time.time()))
    clear_pending();stop_watchdog(p)

def rollback(identifier=None,reason='未确认，已自动恢复原配置'):
    with locked():
        p=pending()
        if p and (identifier is None or p['id']==identifier):rollback_locked(p,reason)

def recover_pending():
    # Transient systemd units do not survive a reboot: restore any unfinished transaction.
    with locked():
        p=pending()
        if p:rollback_locked(p,'配置尚未确认，重启后已恢复原网络配置')
        elif FILE.exists() or FILE.with_suffix('.json.bak').exists():clear_pending()

def apply(data):
    target=normalize(data)
    if data.get('confirm')!='修改网络配置':raise ValueError('请确认要应用网络配置')
    with locked():
        if pending():raise ValueError('已有待确认配置，请先确认保留或恢复原配置')
        devices=read()['devices'];name=str(data.get('device',''))
        current=next((d for d in devices if d['name']==name),None)
        if not current:raise ValueError('请选择有效的有线网卡')
        if current.get('kind')=='wifi':raise ValueError('无线网卡请在 Wi-Fi 连接区域配置，由路由器分配 IP')
        if not current['connected']:raise ValueError('网线未连接，接线后才能应用并验证网络配置')
        current=interface(name)
        if not current['connected']:raise ValueError('网线未连接')
        uid=str(uuid.UUID(current['uuid']))
        if target['ip'] not in [a['ip'] for a in current['addresses']]:
            try:check_free_address(name,target['ip'])
            except Exception:raise ValueError('新 IP 的地址冲突检查未通过，请更换地址或检查链路')
        p=dict(id=secrets.token_hex(8),uuid=uid,device=name,original=profile(uid),target=target,phase='scheduled',expires=time.time()+TIMEOUT,
               original_url='https://'+current['addresses'][0]['ip']+'/device#network' if current['addresses'] else '')
        atomic_json(FILE,p,backup=True)
        executable='/data/envs/py39/bin/python';script=str(pathlib.Path(__file__).resolve())
        try:
            run(['systemd-run','--collect','--unit='+unit(p,'rollback'),'--on-active='+str(TIMEOUT)+'s','--timer-property=AccuracySec=1s',executable,script,'rollback',p['id']],15)
            run(['systemd-run','--collect','--unit='+unit(p,'apply'),executable,script,'apply-worker',p['id']],15)
        except Exception:
            stop_watchdog(p);clear_pending();raise
        return dict(url='https://'+target['ip']+'/device#network',original_url=p['original_url'],
                    target=target,expires=p['expires'],confirmation_seconds=TIMEOUT)

def apply_worker(identifier):
    time.sleep(2)
    with locked():
        p=pending()
        if not p or p['id']!=identifier:return
        if time.time()>=p['expires']:rollback_locked(p);return
        p['phase']='applying';atomic_json(FILE,p,backup=True)
        target=p['target']
        try:
            nm('connection','modify',p['uuid'],'ipv4.method','manual','ipv4.addresses',target['address'],
               'ipv4.gateway',target['gateway'],'ipv4.dns',','.join(target['dns']),'ipv4.ignore-auto-dns','yes','ipv4.never-default','no')
            flush_filesystem(pathlib.Path('/etc/NetworkManager/system-connections'))
            nm('--wait','20','connection','up',p['uuid'],'ifname',p['device'],timeout=30)
            for attempt in range(8):
                verification=verify(p)
                if verification['ok']:break
                time.sleep(1)
            p['verification']=verification
            if not verification['ok']:raise RuntimeError('实际网络参数与填写值不一致：'+','.join(c['label'] for c in verification['checks'] if not c['ok']))
            p['phase']='applied';atomic_json(FILE,p,backup=True)
        except Exception as error:rollback_locked(p,'应用或生效检查失败，已恢复原配置：'+str(error))

def confirm(host,local_address):
    with locked():
        p=pending()
        if not p:raise ValueError('没有待确认配置')
        if time.time()>=p['expires']:
            rollback_locked(p);raise ValueError('确认已超时，已恢复原配置')
        if host.split(':')[0]!=p['target']['ip'] or local_address!=p['target']['ip']:raise ValueError('请从新 IP 地址打开设备管理页后确认')
        if p.get('phase')!='applied':raise ValueError('配置仍在应用中，请等待生效检查完成')
        result=verify(p)
        if not result['ok']:raise ValueError('网络参数检查未通过，暂不能确认保留')
        stop_watchdog(p)
        atomic_json(LAST,dict(id=p['id'],status='confirmed',message='网络配置已核验并保存',device=p['device'],target=p['target'],verification=result,at=time.time()))
        clear_pending()
        return dict(ok=True,verification=result)

if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else ''
    identifier=sys.argv[2] if len(sys.argv)>2 else None
    if action=='rollback':rollback(identifier)
    elif action=='apply-worker':apply_worker(identifier)
    elif action=='recover':recover_pending()
