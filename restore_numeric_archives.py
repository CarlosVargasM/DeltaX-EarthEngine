"""Hydrate existing EarthEngine archives; no provider access."""
import argparse,gzip,hashlib,sqlite3,shutil,os,tempfile
from pathlib import Path
from contextlib import closing

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def restore(root,dest):
    dest.mkdir(parents=True,exist_ok=True)
    for src in sorted(root.rglob('*.sqlite.gz')):
        expected=src.parent.name
        if len(expected)!=64 or any(c not in '0123456789abcdef' for c in expected):
            raise ValueError(f'Invalid archive identity: {src}')
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            p=Path(tmp)/'native.sqlite'
            with gzip.open(src,'rb') as inp,p.open('wb') as out:
                shutil.copyfileobj(inp,out)
            if digest(p)!=expected: raise ValueError(f'Hash mismatch: {src}')
            with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
                if db.execute('pragma integrity_check').fetchall()!=[('ok',)]: raise ValueError(src)
                sources=[r[0] for r in db.execute('select distinct source from acquisition')]
                if not sources:
                    sources=[r[0] for r in db.execute('select distinct source from progress')]
            suffix=sources[0] if len(sources)==1 and sources[0].replace('_','').isalnum() else 'numeric'
            target=dest/f'{expected}-{suffix}.sqlite'
            if target.exists():
                if digest(target)!=expected: raise ValueError(target)
            else: os.replace(p,target)
            print(target,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,default=Path('data/native-archives'))
    ap.add_argument('--dest',type=Path,required=True)
    a=ap.parse_args()
    restore(a.root.resolve(),a.dest.resolve())
