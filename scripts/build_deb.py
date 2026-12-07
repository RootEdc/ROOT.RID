#!/usr/bin/env python3
"""Reproducible architecture-independent Debian package; no dpkg needed on macOS."""
import gzip
import hashlib
import io
import json
import os
import tarfile
import tempfile
from pathlib import Path
from install import install
ROOT=Path(__file__).resolve().parents[1]
CONTROL='''Package: root-rid
Version: 1.0.2
Section: utils
Priority: optional
Architecture: all
Maintainer: root.edc
Depends: python3 (>= 3.9)
Recommends: python3-dbus-fast, python3-nacl, bluez, iw, usbutils
Description: ROOT.RID passive Remote ID research toolkit
 Offline simulation, protocol analysis, SQLite identification/history and curses TUI.
 Live BLE and Wi-Fi reception depend on hardware and optional system packages.
'''

def archive(files):
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode='w',format=tarfile.GNU_FORMAT) as tar:
        directories=set()
        for name,_,_ in files:
            parent=Path(name).parent
            while str(parent) not in ('.',''):
                directories.add('./'+str(parent));parent=parent.parent
        for name in sorted(directories, key=lambda x:(x.count('/'),x)):
            info=tarfile.TarInfo(name+'/');info.type=tarfile.DIRTYPE;info.mode=0o755;info.mtime=0;info.uid=info.gid=0;info.uname=info.gname='root'
            tar.addfile(info)
        for name,data,mode in sorted(files):
            info=tarfile.TarInfo(name);info.size=len(data);info.mode=mode;info.mtime=0;info.uid=info.gid=0;info.uname=info.gname='root'
            tar.addfile(info,io.BytesIO(data))
    return gzip.compress(out.getvalue(),mtime=0)

def member(name,data):
    header=f'{name+"/":<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n'.encode('ascii')
    return header+data+(b'\n' if len(data)%2 else b'')

def build(path):
    with tempfile.TemporaryDirectory() as tmp:
        install(tmp,launcher=True)
        files=[];md5=[]
        for p in Path(tmp).rglob('*'):
            if p.is_file():
                name=str(p.relative_to(tmp));data=p.read_bytes();mode=p.stat().st_mode & 0o777
                files.append(('./'+name,data,mode));md5.append(hashlib.md5(data).hexdigest()+'  '+name)
        postinst=b'#!/bin/sh\nset -e\n/usr/bin/python3 -m compileall -q -f --invalidation-mode=checked-hash /usr/lib/root-rid\n'
        postrm=b'''#!/bin/sh
set -e
if [ "$1" = remove ] || [ "$1" = purge ]; then
/usr/bin/python3 - <<'PYTHON'
from pathlib import Path
root=Path('/usr/lib/root-rid')
for p in root.rglob('__pycache__/*.pyc'):
    p.unlink(missing_ok=True)
for p in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
    if p.is_dir():
        try:p.rmdir()
        except OSError:pass
try:root.rmdir()
except OSError:pass
PYTHON
fi
'''
        control=archive([('./postrm',postrm,0o755),('./control',CONTROL.encode(),0o644),('./postinst',postinst,0o755),('./md5sums',('\n'.join(sorted(md5))+'\n').encode(),0o644)])
        payload=archive(files)
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(b'!<arch>\n'+member('debian-binary',b'2.0\n')+member('control.tar.gz',control)+member('data.tar.gz',payload))
        print(json.dumps({'path':str(path),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}))
if __name__=='__main__':build(ROOT/'dist/root-rid_1.0.2_all.deb')
