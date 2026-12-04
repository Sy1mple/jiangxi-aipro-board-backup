#!/usr/bin/env python3
"""Download and verify the private release package, prepare NVMe, and install."""
import hashlib,json,os,pathlib,subprocess,urllib.request,urllib.parse,zipfile,sys,shutil
REPO='Sy1mple/jiangxi-aipro-board-backup'
def get(url):
 headers={'Accept':'application/octet-stream' if '/assets/' in url else 'application/vnd.github+json'}
 token=os.environ.get('GITHUB_TOKEN')
 if token:headers['Authorization']='Bearer '+token
 # urllib's default redirect retains headers: explicitly remove credentials on signed storage URLs.
 class Redirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,req,fp,code,msg,headers,newurl):
   result=super().redirect_request(req,fp,code,msg,headers,newurl)
   if result and urllib.parse.urlsplit(newurl).hostname!='api.github.com':result.remove_header('Authorization')
   return result
 return urllib.request.build_opener(Redirect()).open(urllib.request.Request(url,headers=headers),timeout=90)
def download(row,target):
 if target.exists() and target.stat().st_size==row['bytes'] and sha(target)==row['sha256']:return
 temp=target.with_name(target.name+'.partial');target.parent.mkdir(parents=True,exist_ok=True)
 h=hashlib.sha256();size=0
 with get(row['api_url']) as source,temp.open('wb') as f:
  while b:=source.read(4*1024*1024):f.write(b);h.update(b);size+=len(b)
 assert size==row['bytes'] and h.hexdigest()==row['sha256'],'Download integrity check failed: '+row['name']
 temp.replace(target)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
 return h.hexdigest()
def main():
 if os.geteuid()!=0:raise RuntimeError('Use sudo --preserve-env=GITHUB_TOKEN python3 deploy.py')
 if pathlib.Path('/opt/edge-lab-platform/app.py').exists():raise RuntimeError('Existing platform detected; refusing to overwrite it')
 if not os.environ.get('GITHUB_TOKEN'):raise RuntimeError('Private repository requires GITHUB_TOKEN with repository read access')
 if os.uname().machine!='aarch64':raise RuntimeError('Only matching ARM64 OrangePi AIpro boards are supported')
 os_release=pathlib.Path('/etc/os-release').read_text()
 if 'ID=ubuntu' not in os_release or 'VERSION_ID="22.04"' not in os_release:raise RuntimeError('Ubuntu 22.04 required')
 smi=subprocess.check_output(['npu-smi','info'],text=True)
 if '310B1' not in smi or '25.2.0' not in smi:raise RuntimeError('Ascend310B1 driver25.2.0 required')
 with get('https://api.github.com/repos/'+REPO+'/releases/tags/deploy-20261204') as r:release=json.load(r)
 assets={a['name']:a for a in release['assets']}
 with get(assets['deployment-manifest.json']['url']) as r:manifest=json.load(r)
 version=pathlib.Path('/usr/local/Ascend/ascend-toolkit/latest/version.cfg').read_text()
 if version!=manifest['toolkit_version_cfg']:raise RuntimeError('CANN version does not match verified package')
 subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name('prepare_nvme.py'))],check=True)
 if shutil.disk_usage('/data').free<manifest.get('minimum_initial_free_bytes',100*1024**3):raise RuntimeError('Insufficient /data free space for download, extraction and runtime backup')
 base=pathlib.Path('/data/aipro-github-deploy-20261204');base.mkdir(exist_ok=True)
 support=manifest['support'];download(support,base/'support.zip')
 with zipfile.ZipFile(base/'support.zip') as z:
  for name in z.namelist():
   rel=pathlib.PurePosixPath(name)
   if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('Unsafe archive path')
  z.extractall(base)
 for row in manifest['payloads']:
  target=base/row['file'];target.parent.mkdir(exist_ok=True)
  if target.exists() and sha(target)==row['sha256']:continue
  temp=target.with_suffix(target.suffix+'.assembling')
  with temp.open('wb') as out:
   for part in row['parts']:
    chunk=base/part['name'];download(part,chunk)
    with chunk.open('rb') as f:
     while b:=f.read(4*1024*1024):out.write(b)
  assert temp.stat().st_size==row['bytes'] and sha(temp)==row['sha256'],'Payload integrity failed'
  temp.replace(target)
  for part in row['parts']:(base/part['name']).unlink(missing_ok=True)
 os.environ.setdefault('HOME','/root')
 subprocess.run([sys.executable,str(base/'install.py'),'--replace-runtime'],check=True)
 print('DEPLOYMENT_COMPLETE: https://<board-IP>/')
if __name__=='__main__':main()
