"""NetworkManager D-Bus writer. Receive credentials on stdin, never argv."""
import json,sys,uuid
import dbus

def create(data):
    uid=str(uuid.uuid4())
    settings={
        'connection':{'id':'edge-lab-wifi-'+uid[:8],'uuid':uid,'type':'802-11-wireless','interface-name':data['device'],'autoconnect':dbus.Boolean(False)},
        '802-11-wireless':{'ssid':dbus.ByteArray(data['ssid'].encode('utf8')),'mode':'infrastructure'},
        'ipv4':{'method':'auto','route-metric':dbus.Int64(data['metric'])},
        'ipv6':{'method':'auto','route-metric':dbus.Int64(data['metric'])}}
    if data.get('bssid'):settings['802-11-wireless']['bssid']=dbus.ByteArray(bytes.fromhex(data['bssid'].replace(':','')))
    if data['security']!='open':
        settings['802-11-wireless']['security']='802-11-wireless-security'
        settings['802-11-wireless-security']={'key-mgmt':'sae' if data['security']=='sae' else 'wpa-psk','psk':data['password'],'psk-flags':dbus.UInt32(0)}
    bus=dbus.SystemBus()
    manager=dbus.Interface(bus.get_object('org.freedesktop.NetworkManager','/org/freedesktop/NetworkManager/Settings'),'org.freedesktop.NetworkManager.Settings')
    manager.AddConnection(dbus.Dictionary({k:dbus.Dictionary(v,signature='sv') for k,v in settings.items()},signature='sa{sv}'))
    return uid

if __name__=='__main__':
    try:print(json.dumps({'uuid':create(json.load(sys.stdin))}))
    except Exception:
        print('无法创建无线连接配置，请检查无线驱动与 NetworkManager',file=sys.stderr);sys.exit(1)
