#!/usr/bin/env python3
"""Mount one unambiguous NVMe data disk; format only a signature-free blank disk."""
import argparse,json,os,pathlib,subprocess,time
def run(*args):return subprocess.check_output(args,text=True).strip()
def select_disk(disks):
 candidates=[d for d in disks if d['name'].startswith('nvme') and d['type']=='disk']
 if len(candidates)!=1:raise RuntimeError('Expected exactly one NVMe disk; refusing ambiguous selection')
 d=candidates[0]
 def walk(r):
  yield r
  for c in r.get('children',[]):yield from walk(c)
 for r in walk(d):
  if any(r.get('mountpoints') or []):raise RuntimeError('NVMe is already mounted elsewhere; refusing to modify it')
 if int(d['size'])<60*1024**3:raise RuntimeError('NVMe is too small or reports an abnormal capacity')
 return d
def main(check=False):
 if os.geteuid()!=0:raise RuntimeError('Run with sudo')
 target=pathlib.Path('/data')
 if os.path.ismount(target):
  source=run('findmnt','-n','-o','SOURCE','/data').split('[')[0]
  if not source.startswith('/dev/nvme'):raise RuntimeError('/data is mounted from a non-NVMe source; inspect manually')
  print('DATA_ALREADY_MOUNTED',source)
  if check:return
  part=source;blank=False;disk=None
 else:part=None
 if part is None and target.exists() and any(target.iterdir()):raise RuntimeError('Unmounted /data contains files; refusing to cover them')
 if part is None:
  disk=select_disk(json.loads(run('lsblk','-b','-J','-o','NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS'))['blockdevices'])
  dev='/dev/'+disk['name'];children=disk.get('children',[])
  if not children:
   if run('wipefs','--no-act','--output','TYPE',dev).strip():raise RuntimeError('Disk has signatures; refusing automatic formatting')
   if disk.get('fstype'):raise RuntimeError('Existing disk filesystem needs manual review')
   part=dev+'p1';blank=True
  elif len(children)==1 and children[0].get('fstype')=='ext4':
   part='/dev/'+children[0]['name'];blank=False
  else:raise RuntimeError('Existing partitions are not one ext4 partition; no data modified')
 print('PLAN',part,'FORMAT_BLANK_DISK' if blank else 'MOUNT_EXISTING_EXT4',part)
 if check:return
 if blank:
  subprocess.run(['parted','-s',dev,'mklabel','gpt','mkpart','primary','ext4','1MiB','100%'],check=True)
  subprocess.run(['udevadm','settle'],check=True)
  subprocess.run(['mkfs.ext4','-m','1','-L','edge-data',part],check=True)
 uuid=run('blkid','-s','UUID','-o','value',part)
 fstab=pathlib.Path('/etc/fstab');old=fstab.read_text();lines=[];found=False
 for line in old.splitlines():
  fields=line.split()
  if fields and not line.lstrip().startswith('#') and len(fields)>1 and fields[1]=='/data':
   if found:raise RuntimeError('Duplicate /data rules; inspect fstab')
   found=True;line='UUID='+uuid+' /data ext4 defaults,nofail,x-systemd.device-timeout=10s 0 2'
  lines.append(line)
 if not found:lines.append('UUID='+uuid+' /data ext4 defaults,nofail,x-systemd.device-timeout=10s 0 2')
 backup=pathlib.Path('/etc/fstab.edge-backup-'+time.strftime('%Y%m%d-%H%M%S'));backup.write_text(old);backup.chmod(0o600)
 temp=pathlib.Path('/etc/fstab.edge-next');temp.write_text('\n'.join(lines)+'\n');temp.chmod(0o644);os.replace(temp,fstab)
 target.mkdir(exist_ok=True)
 subprocess.run(['systemctl','daemon-reload'],check=True)
 if not os.path.ismount('/data'):subprocess.run(['mount','/data'],check=True)
 assert os.path.ismount('/data')
 print('DATA_READY',part,uuid)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--check-only',action='store_true');main(p.parse_args().check_only)
