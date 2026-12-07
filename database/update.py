"""Explicit, bounded HTTPS updates; all lookups work offline."""
import hashlib
import tempfile
import urllib.request
from pathlib import Path
FAA_URL='https://raw.githubusercontent.com/jlrjr/faa-rid-lookup/master/drone_serials.db'

def update_faa(store):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'faa.db';digest=hashlib.sha256();size=0
        request=urllib.request.Request(FAA_URL,headers={'User-Agent':'ROOT.RID/1.0'})
        with urllib.request.urlopen(request,timeout=20) as response, path.open('wb') as out:
            if not response.url.startswith('https://'):
                raise ValueError('Refusing non-HTTPS database update')
            while True:
                chunk=response.read(65536)
                if not chunk:break
                size+=len(chunk)
                if size>32*1024*1024:raise ValueError('Database download exceeds 32 MiB')
                digest.update(chunk);out.write(chunk)
        if path.read_bytes()[:16]!=b'SQLite format 3\0':
            raise ValueError('Downloaded file is not SQLite')
        result=store.import_faa(path)
        return {**result,'source_url':FAA_URL,'sha256':digest.hexdigest(),'bytes':size}
