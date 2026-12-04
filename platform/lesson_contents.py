"""A tidy root listing while preserving every original file path and Contents API."""
import json
import os
import re
from contextvars import ContextVar
from pathlib import Path

from jupyter_server.services.contents.largefilemanager import LargeFileManager

_HIDDEN_ROOTS=ContextVar('edge_lesson_hidden_roots',default=None)
_ROOT_DIAGNOSTICS={'aclinit.json','fusion_result.json','official-features.npz',
                   'offline_encoder.official.om','offline_encoder_current.om','export_features.py',
                   '官方模型来源.json','原生NPU模型来源.json','font-license.txt',
                   'verify_dataset.py','verify_dataset_offline.py'}

class LessonContentsManager(LargeFileManager):
    def _layout(self):
        try:
            layout=json.loads((Path(self.root_dir)/'.edge-lab-layout.json').read_text(encoding='utf-8'))
            if layout.get('version')!=1:return None
            for role,key in [('materials','materials'),('results','results')]:
                name=layout[key]
                if not isinstance(name,str) or name in ('.','..') or '/' in name or '\\' in name:return None
                folder=Path(self.root_dir)/name
                if folder.is_symlink():return None
                marker=json.loads((folder/'.edge-layout-owner.json').read_text(encoding='utf-8'))
                if marker!=dict(app='edge-lab-platform',role=role):return None
            return layout
        except (OSError,ValueError,TypeError,KeyError):return None

    def should_list(self,name):
        hidden=_HIDDEN_ROOTS.get()
        if hidden is not None:
            diagnostic=name in _ROOT_DIAGNOSTICS or re.fullmatch(r'kernel_meta(?:_[A-Za-z0-9]+)?',name)
            diagnostic=diagnostic or (name.startswith(('verification-','conversion-','debug-')) and Path(name).suffix in ('.log','.json'))
            if name in hidden or diagnostic:return False
        return super().should_list(name)

    def _sync_links(self,layout):
        root=Path(self.root_dir)
        for key,names_key in [('materials','support_files'),('results','result_files')]:
            folder=root/layout[key]
            for name in layout.get(names_key,[]):
                if not isinstance(name,str) or name in ('.','..') or '/' in name or '\\' in name:continue
                source=root/name;alias=folder/name;expected='../'+name
                if source.exists():
                    if not alias.exists() and not alias.is_symlink():alias.symlink_to(expected)
                elif alias.is_symlink() and os.readlink(alias)==expected:
                    alias.unlink()  # Only remove our own dangling navigation link.

    def _dir_model(self,path,content=True):
        if not content:return super()._dir_model(path,content=content)
        layout=self._layout()
        if layout and path.strip('/') in ('',layout['materials'],layout['results']):self._sync_links(layout)
        hidden=None
        if layout and not path.strip('/'):
            hidden=frozenset(name for name in layout.get('hidden_roots',[]) if isinstance(name,str) and '/' not in name and '\\' not in name)
        token=_HIDDEN_ROOTS.set(hidden)
        try:return super()._dir_model(path,content=content)
        finally:_HIDDEN_ROOTS.reset(token)
