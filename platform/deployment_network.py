"""Resolve this board's Docker bridge gateway without changing any network."""
import ipaddress,json,subprocess

def broker_url():
    raw=subprocess.check_output(['docker','network','inspect','bridge'],text=True,timeout=10)
    networks=json.loads(raw)
    addresses=[row.get('Gateway') for row in networks[0].get('IPAM',{}).get('Config',[]) if row.get('Gateway')]
    for value in addresses:
        address=ipaddress.ip_address(value)
        if address.version==4:return 'https://'+str(address)+'/internal/npu-jobs'
    raise RuntimeError('Docker bridge lacks an IPv4 gateway; cannot connect the notebook NPU scheduler')
