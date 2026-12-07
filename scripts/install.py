#!/usr/bin/env python3
"""Build a relocatable installation tree. Does not install dependencies or alter radios."""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
MODULES = ['core','scanner','decoder','database','simulator','security_lab','pcap','history','ui','hardware','vendor']
FILES = ['main.py','config.yaml','requirements.txt','README.md','CHANGELOG.md','PROGRESS.md','LICENSE','THIRD_PARTY_NOTICES.md']

def install(dest, prefix='/usr', launcher=False):
    dest=Path(dest).resolve()
    prefix=Path(prefix)
    if not prefix.is_absolute() or '..' in prefix.parts:
        raise ValueError('Prefix must be absolute')
    base=dest / prefix.relative_to('/')
    app=base/'lib/root-rid'
    if app.is_symlink(): raise ValueError('Refusing symlink installation directory')
    if app.exists() and not (app/'root-rid-install-manifest.json').exists():
        raise ValueError('Refusing to overwrite an unowned installation directory')
    app.mkdir(parents=True,exist_ok=True)
    # Reproducible package timestamps must not preserve stale equal-size bytecode.
    for cache in app.rglob('__pycache__/*.pyc'):
        cache.unlink()
    owned=[]
    def copy(src, target):
        if target.is_symlink(): raise ValueError('Refusing symlink: '+str(target))
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,target);os.chmod(target,0o644)
        owned.append('/'+str(target.relative_to(dest)))
    for module in MODULES+['data','docs','licenses','packaging']:
        for src in (ROOT/module).rglob('*'):
            if src.is_file() and '__pycache__' not in src.parts:
                copy(src,app/src.relative_to(ROOT))
    for name in FILES:
        if (ROOT/name).exists(): copy(ROOT/name,app/name)
    # Install regression suite and hardware helper; no upstream transmitters.
    for folder in ('tests','scripts'):
        for src in (ROOT/folder).glob('*'):
            if src.is_file(): copy(src,app/folder/src.name)
    executable=base/'bin/root-rid'
    executable.parent.mkdir(parents=True,exist_ok=True)
    if executable.exists() and not executable.read_text().startswith('#!/bin/sh\n# ROOT.RID'):
        raise ValueError('Refusing to overwrite an unrelated command')
    executable.write_text('#!/bin/sh\n# ROOT.RID managed command\nexport PATH="/usr/sbin:/sbin:$PATH"\nexec /usr/bin/python3 "'+str(prefix/'lib/root-rid/main.py')+'" "$@"\n')
    executable.chmod(0o755);owned.append('/'+str(executable.relative_to(dest)))
    desktop=base/'share/applications/root-rid.desktop'
    copy(ROOT/'packaging/root-rid.desktop',desktop)
    if launcher:
        copy(ROOT/'packaging/cardputer-root-rid.desktop',dest/'usr/share/APPLaunch/applications/root-rid.desktop')
    manifest=app/'root-rid-install-manifest.json'
    owned.append('/'+str(manifest.relative_to(dest)))
    manifest.write_text(json.dumps({'name':'ROOT.RID','version':'1.0.2','files':owned},indent=2))
    return manifest

def uninstall(dest, prefix='/usr'):
    dest=Path(dest).resolve();app=dest/Path(prefix).relative_to('/')/'lib/root-rid'
    manifest=app/'root-rid-install-manifest.json'
    if not manifest.exists(): raise ValueError('No ROOT.RID install manifest found')
    entries=json.loads(manifest.read_text())
    if entries.get('name')!='ROOT.RID': raise ValueError('Invalid ownership manifest')
    for item in entries['files']:
        rel=Path(item)
        if not rel.is_absolute() or '..' in rel.parts: raise ValueError('Unsafe manifest path')
        target=dest/rel.relative_to('/')
        allowed=target.is_relative_to(app) or target in (dest/Path(prefix).relative_to('/')/'bin/root-rid',dest/Path(prefix).relative_to('/')/'share/applications/root-rid.desktop',dest/'usr/share/APPLaunch/applications/root-rid.desktop')
        if not allowed or not target.resolve().is_relative_to(dest): raise ValueError('Unsafe uninstall target')
    for item in reversed(entries['files']):
        target=dest/Path(item).relative_to('/')
        if target.exists() and target.is_file(): target.unlink()
    for p in sorted(app.rglob('*'),key=lambda p:len(p.parts),reverse=True):
        if p.is_dir():
            try:p.rmdir()
            except OSError:pass
    try:app.rmdir()
    except OSError:pass
    # User history and settings are deliberately retained.

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['install','uninstall']);p.add_argument('--destdir',default='/');p.add_argument('--prefix',default='/usr');p.add_argument('--launcher',action='store_true');a=p.parse_args()
    if a.action=='install': print(install(a.destdir,a.prefix,a.launcher))
    else: uninstall(a.destdir,a.prefix)
if __name__=='__main__':main()
