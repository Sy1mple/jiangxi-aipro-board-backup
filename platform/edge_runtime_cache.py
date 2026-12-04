"""Transparent, private compiler caches for all platform notebook kernels.

Only compiler storage options are configured. Model code, precision, RNG state,
optimizer operations, synchronization choices and student files are untouched.
Trusted precompiled binaries are copied into each project's own writable cache.
"""
import hashlib
import importlib.abc
import importlib.machinery
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
import tempfile

SEEDS = Path('/usr/local/share/edge-lab-compiler-cache/v1')
LAST_STATUS = dict(enabled=False, reason='not-installed')


def runtime_identity():
    toolkit = Path('/usr/local/Ascend/ascend-toolkit/latest').resolve()
    versions = {}
    for package in ('torch', 'torch-npu'):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = 'missing'
    info = toolkit / 'aarch64-linux/ascend_toolkit_install.info'
    return dict(target='Ascend310B1', toolkit=str(toolkit), packages=versions,
                toolkit_info_sha256=hashlib.sha256(info.read_bytes()).hexdigest()
                if info.is_file() else 'missing')


def _root_owned(path, checked=None):
    # Published caches and their parent directories must not be user writable.
    pending = []
    for item in (path, *path.parents):
        if checked is not None and item in checked:
            break
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            return False
        if checked is not None and stat.S_ISDIR(info.st_mode):
            pending.append(item)
    if checked is not None:
        checked.update(pending)
    return True


def seed_cache(destination, identity, seeds=SEEDS):
    """Seed only compatible, root-published, hash-verified compiler artifacts.

    A completed manifest is checked once per project/runtime generation. New
    operators compile normally. No user-generated cache is shared with anyone.
    """
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    manifests = []
    checked = set()
    if not seeds.is_dir():
        return dict(copied=0, manifests=[])
    for source in sorted(seeds.iterdir()):
        if not source.is_dir():
            continue
        manifest_file = source / 'manifest.json'
        if not manifest_file.is_file() or not _root_owned(manifest_file, checked):
            continue
        raw = manifest_file.read_bytes()
        manifest = json.loads(raw)
        if manifest.get('runtime') != identity:
            continue
        digest = hashlib.sha256(raw).hexdigest()
        marker = destination.parent / ('.seed-' + digest)
        if marker.is_file():
            manifests.append(digest)
            continue
        for name, expected in manifest.get('files', {}).items():
            relative = PurePosixPath(name)
            if (relative.is_absolute() or '..' in relative.parts or '\\' in name
                    or relative.suffix not in ('.o', '.json', '.ini')):
                raise ValueError('Invalid compiler artifact path')
            src = source / 'kernel_cache' / name
            dst = destination / name
            if not _root_owned(src, checked) or not src.is_file():
                raise ValueError('Untrusted compiler artifact')
            if hashlib.sha256(src.read_bytes()).hexdigest() != expected:
                raise ValueError('Compiler artifact checksum mismatch')
            if dst.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            # Never hardlink shared files into a student-writable directory.
            fd, temporary = tempfile.mkstemp(prefix='.seed-', dir=str(dst.parent))
            try:
                with os.fdopen(fd, 'wb') as stream, src.open('rb') as source_stream:
                    shutil.copyfileobj(source_stream, stream)
                # An existing file from another kernel always wins.
                try:
                    os.link(temporary, dst)
                    copied += 1
                except FileExistsError:
                    pass
            finally:
                os.unlink(temporary)
        marker.touch()
        manifests.append(digest)
    return dict(copied=copied, manifests=manifests)


def configure_environment():
    # Explicit settings supplied by an application or user take precedence.
    if 'ASCEND_CACHE_PATH' in os.environ or 'ACL_OP_COMPILER_CACHE_DIR' in os.environ:
        return dict(enabled=False, reason='explicit-cache-configuration')
    if os.environ.get('ACL_OP_COMPILER_CACHE_MODE', 'enable') != 'enable':
        return dict(enabled=False, reason='explicit-cache-mode')
    identity = runtime_identity()
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    # Changing driver/firmware invalidates the private writable generation too.
    extra = []
    for name in ('/usr/local/Ascend/driver/version.info',
                 '/usr/local/Ascend/firmware/version.info'):
        path = Path(name)
        try:
            if path.is_file():
                extra.append(hashlib.sha256(path.read_bytes()).hexdigest())
        except PermissionError:
            pass  # Some vendor firmware directories are root-only.
    platform = SEEDS / 'platform.json'
    if platform.is_file():
        extra.append(hashlib.sha256(platform.read_bytes()).hexdigest())
    generation = hashlib.sha256((key + ''.join(extra)).encode()).hexdigest()[:16]
    base = Path(os.environ.get('XDG_CACHE_HOME', str(Path.home() / '.cache')))
    cache = base / 'edge-runtime' / generation
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = cache / 'kernel_cache'
    destination.mkdir(exist_ok=True, mode=0o700)
    result = seed_cache(destination, identity)
    os.environ.setdefault('ASCEND_CACHE_PATH', str(cache))
    os.environ.setdefault('ACL_OP_COMPILER_CACHE_DIR', str(destination))
    os.environ.setdefault('ACL_OP_COMPILER_CACHE_MODE', 'enable')
    return dict(enabled=True, cache=str(destination), **result)


def _configure_torch_npu(module):
    # torch 2.1's extension supports these options through set_option; use the
    # API as well as the env vars, without importing torch in a CPU-only kernel.
    if os.environ.get('ACL_OP_COMPILER_CACHE_MODE') == 'enable':
        module.npu.set_option({
            'ACL_OP_COMPILER_CACHE_MODE': 'enable',
            'ACL_OP_COMPILER_CACHE_DIR': os.environ['ACL_OP_COMPILER_CACHE_DIR'],
        })


class _Loader:
    def __init__(self, original):
        self.original = original

    def create_module(self, spec):
        method = getattr(self.original, 'create_module', None)
        return method(spec) if method else None

    def exec_module(self, module):
        global LAST_STATUS
        try:
            LAST_STATUS = configure_environment()
        except Exception as error:
            LAST_STATUS = dict(enabled=False, reason=type(error).__name__)
        self.original.exec_module(module)
        try:
            if LAST_STATUS['enabled']:
                _configure_torch_npu(module)
                LAST_STATUS['torch_options_applied'] = True
        except Exception as error:
            # Compiler acceleration must never prevent normal student imports.
            LAST_STATUS['torch_options_applied'] = False
            LAST_STATUS['option_error'] = type(error).__name__

    def __getattr__(self, name):
        return getattr(self.original, name)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != 'torch_npu':
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec and spec.loader:
            spec.loader = _Loader(spec.loader)
            sys.meta_path.remove(self)
        return spec


def install():
    """Configure a new kernel only; fail open if its cache is unavailable."""
    global LAST_STATUS
    if os.environ.get('EDGE_RUNTIME_COMPILER_CACHE', '1') == '0':
        return dict(enabled=False, reason='administrator-disabled')
    try:
        if 'torch_npu' in sys.modules:
            LAST_STATUS = configure_environment()
            if LAST_STATUS['enabled']:
                _configure_torch_npu(sys.modules['torch_npu'])
        elif not any(isinstance(finder, _Finder) for finder in sys.meta_path):
            sys.meta_path.insert(0, _Finder())
            LAST_STATUS = dict(enabled=True, deferred_until='torch_npu import')
        return LAST_STATUS
    except Exception as error:
        return dict(enabled=False, reason=type(error).__name__)
