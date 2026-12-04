"""Root-only publication of verified compiler binaries; run at platform boot."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile

SOURCE = Path('/data/envs/py39/share/edge-lab-teaching/performance-cache-v1')
TARGET = Path('/usr/local/share/edge-lab-compiler-cache/v1')


def trusted_file(path, boundary):
    if not path.is_file():
        raise ValueError('Missing publication artifact')
    for item in (path, *path.parents):
        info = item.lstat()
        if item.is_symlink() or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError('Untrusted publication artifact: ' + str(item))
        if item == boundary:
            return
    raise ValueError('Artifact outside publication root')


def atomic(path, data):
    fd, temporary = tempfile.mkstemp(prefix='.publish-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    if os.geteuid() != 0:
        raise PermissionError('Root publication required')
    TARGET.mkdir(parents=True, exist_ok=True, mode=0o755)
    versions = {}
    for name in ('/usr/local/Ascend/driver/version.info',
                 '/usr/local/Ascend/firmware/version.info'):
        path = Path(name)
        versions[name] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    atomic(TARGET/'platform.json', json.dumps(versions, sort_keys=True).encode())
    report = []
    for course in sorted(SOURCE.iterdir()):
        manifest = course/'manifest.json'
        if not manifest.is_file():
            continue
        trusted_file(manifest, SOURCE)
        raw = manifest.read_bytes()
        info = json.loads(raw)
        if not info.get('files'):
            continue
        generation = course.name + '-' + hashlib.sha256(raw).hexdigest()[:16]
        output = TARGET/generation
        if output.exists():
            continue
        temporary = Path(tempfile.mkdtemp(prefix='.generation-', dir=str(TARGET)))
        try:
            for name, expected in info['files'].items():
                relative = PurePosixPath(name)
                if relative.is_absolute() or '..' in relative.parts or '\\' in name or relative.suffix not in ('.o', '.json', '.ini'):
                    raise ValueError('Invalid compiler artifact path')
                src = course/'kernel_cache'/name
                trusted_file(src, SOURCE)
                data = src.read_bytes()
                if hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError('Compiler checksum mismatch')
                dst = temporary/'kernel_cache'/name
                dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                dst.write_bytes(data)
                dst.chmod(0o644)
            (temporary/'manifest.json').write_bytes(raw)
            (temporary/'manifest.json').chmod(0o644)
            temporary.chmod(0o755)
            os.rename(temporary, output)
            report.append(dict(course=course.name, artifacts=len(info['files'])))
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
    print(json.dumps(report))


if __name__ == '__main__':
    main()
