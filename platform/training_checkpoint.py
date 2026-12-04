"""Opt-in safe-boundary training checkpoints; legacy lessons are unaffected."""
import json
import os
import time
import uuid
import stat
from pathlib import Path


def _durable_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with temporary.open('w', encoding='utf8') as stream:
            json.dump(value, stream);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name == 'posix':
            fd = os.open(str(path.parent), os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
    finally:
        temporary.unlink(missing_ok=True)


class TrainingCheckpoints:
    def __init__(self, writer, step, workspace='.', interval=60):
        self.writer, self.step, self.interval = writer, step, interval
        self.folder = Path(workspace)/'.edge-training-checkpoints'/uuid.uuid4().hex
        self.last_saved = 0

    def __enter__(self):
        try:boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except OSError:boot_id=None
        _durable_json(self.folder/'active.json', dict(pid=os.getpid(),boot_id=boot_id))
        return self

    def boundary(self, force=False):
        requests = list((self.folder/'requests').glob('*.json'))
        if not (force or requests or time.monotonic()-self.last_saved >= self.interval):return
        self.writer()  # Only the training thread may read changing model tensors.
        self.last_saved = time.monotonic()
        for request in requests:
            value = json.loads(request.read_text(encoding='utf8'))
            _durable_json(self.folder/'acks'/request.name, dict(request=value['request'], step=self.step(), durable=True))
            request.unlink()

    def __exit__(self, kind, value, traceback):
        if kind is None:
            self.boundary(force=True)
            _durable_json(self.folder/'done.json', dict(step=self.step(), durable=True))
        else:
            _durable_json(self.folder/'error.json', dict(error=str(kind.__name__)))
        (self.folder/'active.json').unlink(missing_ok=True)


def request_training_checkpoints(workspace, timeout=600):
    root = Path(workspace).resolve()
    registry = root/'.edge-training-checkpoints'
    if not registry.exists():return []
    if registry.is_symlink():raise ValueError('Invalid checkpoint registry')
    deadline = time.monotonic()+timeout
    pending=[];results=[]
    for active in registry.glob('*/active.json'):
        folder=active.parent
        if folder.is_symlink() or not folder.resolve().is_relative_to(root):raise ValueError('Invalid checkpoint session')
        ident=uuid.uuid4().hex
        _safe_control(root,folder/'requests'/(ident+'.json'),dict(request=ident))
        pending.append((folder,ident))
    while pending:
        for folder,ident in pending[:]:
            ack=folder/'acks'/(ident+'.json')
            if (folder/'error.json').exists():raise RuntimeError('Training failed; only its previous checkpoint is available')
            if ack.exists() or (folder/'done.json').exists():
                value=_safe_control(root,ack if ack.exists() else folder/'done.json')
                if value.get('durable') is not True:raise RuntimeError('Invalid checkpoint confirmation')
                if ack.exists() and value.get('request')!=ident:raise RuntimeError('Mismatched checkpoint confirmation')
                results.append(value);pending.remove((folder,ident))
        if not pending:break
        if time.monotonic()>=deadline:raise TimeoutError('Training has not reached a saved safe boundary; save was not confirmed')
        time.sleep(.1)
    return results


def retire_training_sessions(workspace, reason):
    """Archive leases only after the caller confirmed the old container is gone.

    This does not acknowledge a save, alter a model, or retire a live session.
    The scheduler calls it between successful container creation and startup.
    """
    root=Path(workspace).resolve();registry=root/'.edge-training-checkpoints'
    if not registry.exists():return []
    if registry.is_symlink():raise ValueError('Invalid checkpoint registry')
    retired=[]
    for active in registry.glob('*/active.json'):
        folder=active.parent
        if folder.is_symlink():raise ValueError('Invalid checkpoint session')
        _safe_control(root,active,retire_reason=reason)
        retired.append(dict(session=folder.name,reason=reason,save_confirmed=False))
    return retired


def _safe_control(root, path, value=None, *, retire_reason=None):
    """The host runs as root: pin each directory and reject workspace symlinks."""
    parts=path.relative_to(root).parts
    if os.name!='posix':
        for index in range(1,len(parts)+1):
            if root.joinpath(*parts[:index]).is_symlink():raise ValueError('Checkpoint links are forbidden')
        if value is None:
            result=json.loads(path.read_text(encoding='utf8'))
            if retire_reason is not None:
                _durable_json(path.with_name('interrupted-'+uuid.uuid4().hex+'.json'),dict(previous_session=result,reason=retire_reason,save_confirmed=False))
                path.unlink()
            return result
        _durable_json(path,value);return
    directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            if value is not None:
                try:
                    os.mkdir(part,0o755,dir_fd=directory)
                except FileExistsError:pass
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
            if value is not None and os.geteuid()==0:os.fchown(child,1000,1000)
            os.close(directory);directory=child
        if value is None:
            fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
            with os.fdopen(fd,'rb') as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):raise ValueError('Invalid checkpoint control file')
                raw=stream.read(65537)
            if len(raw)>65536:raise ValueError('Checkpoint control file too large')
            result=json.loads(raw)
            if retire_reason is not None:
                archive='interrupted-'+uuid.uuid4().hex+'.json'
                fd=os.open(archive,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644,dir_fd=directory)
                with os.fdopen(fd,'w',encoding='utf8') as stream:
                    if os.geteuid()==0:os.fchown(stream.fileno(),1000,1000)
                    json.dump(dict(previous_session=result,reason=retire_reason,save_confirmed=False),stream);stream.flush();os.fsync(stream.fileno())
                os.fsync(directory)
                os.unlink(parts[-1],dir_fd=directory);os.fsync(directory)
            return result
        temporary='request-'+uuid.uuid4().hex+'.tmp'
        fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644,dir_fd=directory)
        with os.fdopen(fd,'w',encoding='utf8') as stream:
            if os.geteuid()==0:os.fchown(stream.fileno(),1000,1000)
            json.dump(value,stream);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,parts[-1],src_dir_fd=directory,dst_dir_fd=directory);os.fsync(directory)
    finally:os.close(directory)
