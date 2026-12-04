"""Durable metadata replacement and Linux filesystem writeback barriers."""
import ctypes,json,logging,os,pathlib,secrets,stat,sys

def fsync_directory(path):
    if os.name!='posix':return
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def atomic_bytes(path,data,mode=0o600):
    path=pathlib.Path(path)
    tmp=path.with_name('.'+path.name+'.'+secrets.token_hex(8)+'.tmp')
    try:
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,mode)
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fsync_directory(path.parent)
    finally:
        if tmp.exists():tmp.unlink()

def atomic_json(path,value,backup=False):
    path=pathlib.Path(path)
    if backup and path.exists():
        raw=path.read_bytes();json.loads(raw)
        atomic_bytes(path.with_suffix(path.suffix+'.bak'),raw)
    atomic_bytes(path,json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8'))

def load_json(path,default,validate=lambda value:True):
    path=pathlib.Path(path);backup=path.with_suffix(path.suffix+'.bak')
    if not path.exists() and not backup.exists():return default
    for candidate in [path,backup]:
        try:
            value=json.loads(candidate.read_bytes())
            if not validate(value):raise ValueError('Invalid metadata structure')
        except (OSError,ValueError,TypeError):continue
        if candidate!=path:
            logging.warning('Recovered persistent metadata from %s',backup)
            atomic_json(path,value)
        return value
    raise RuntimeError('持久化记录损坏，请恢复备份；平台不会创建空白记录覆盖原数据：'+str(path))

def flush_filesystem(path):
    """Wait for data and metadata on this filesystem; propagate I/O errors."""
    if not sys.platform.startswith('linux'):
        fsync_directory(path);return
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.syncfs(fd)!=0:
            error=ctypes.get_errno();raise OSError(error,os.strerror(error))
    finally:os.close(fd)

def read_document(root,relative,limit=128*1024**2):
    """Open every path component without following student-created symlinks."""
    root=pathlib.Path(root);parts=pathlib.PurePosixPath(relative).parts
    if not parts or any(p in ('.','..') or p.startswith('.') for p in parts) or pathlib.PurePosixPath(relative).is_absolute():
        raise ValueError('实验文件路径无效')
    if os.name!='posix':
        path=root.joinpath(*parts)
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):raise ValueError('实验文件不能使用目录链接')
        with path.open('rb') as f:raw=f.read(limit+1)
    else:
        directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
                os.close(directory);directory=child
            fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
            with os.fdopen(fd,'rb') as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise ValueError('实验文件类型无效')
                raw=f.read(limit+1)
        finally:os.close(directory)
    if len(raw)>limit:raise ValueError('保存进度的当前文档超过 128 MiB')
    return raw

def restore_document(root,relative,data):
    parts=pathlib.PurePosixPath(relative).parts
    if not parts or pathlib.PurePosixPath(relative).is_absolute() or any(p.startswith('.') for p in parts):raise ValueError('恢复文件路径无效')
    if os.name!='posix':
        target=pathlib.Path(root).joinpath(*parts);target.parent.mkdir(parents=True,exist_ok=True)
        if not target.parent.resolve().is_relative_to(pathlib.Path(root).resolve()):raise ValueError('恢复路径越界')
        atomic_bytes(target,data,0o644);return
    directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);tmp='.restore-'+secrets.token_hex(12)
    try:
        for part in parts[:-1]:
            try:os.mkdir(part,0o755,dir_fd=directory)
            except FileExistsError:pass
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
            if os.geteuid()==0:os.fchown(child,1000,1000)
            os.close(directory);directory=child
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644,dir_fd=directory)
        with os.fdopen(fd,'wb') as f:
            if os.geteuid()==0:os.fchown(f.fileno(),1000,1000)
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,parts[-1],src_dir_fd=directory,dst_dir_fd=directory);os.fsync(directory)
    finally:
        try:os.unlink(tmp,dir_fd=directory)
        except FileNotFoundError:pass
        os.close(directory)
