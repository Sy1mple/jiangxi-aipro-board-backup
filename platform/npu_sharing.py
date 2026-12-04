"""Enable the driver container-sharing mode for the teaching platform."""
import re,subprocess

def sharing_enabled():
    p=subprocess.run(['/usr/local/sbin/npu-smi','info','-t','device-share','-i','0','-c','0'],capture_output=True,text=True,timeout=10)
    return p.returncode==0 and bool(re.search(r'Device-share\s+Status\s*:\s*True',p.stdout,re.I))

def ensure_shared():
    if not sharing_enabled():
        # The administrator requested concurrent classroom containers. Keep
        # their filesystem/PID namespaces private; share only the accelerator.
        p=subprocess.run(['/usr/local/sbin/npu-smi','set','-t','device-share','-i','0','-c','0','-d','1'],input='y\n',capture_output=True,text=True,timeout=15)
        if p.returncode or not sharing_enabled():raise RuntimeError('NPU 容器共享模式未就绪，请检查驱动配置')
    return True

if __name__=='__main__':
    ensure_shared();print('NPU container sharing enabled')
