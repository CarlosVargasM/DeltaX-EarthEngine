"""Replay completed checkpoint archives in chronological order, one uploaded block at a time."""
import argparse,hashlib,json,os,re,sqlite3,subprocess,tempfile
from pathlib import Path
import numpy as np
from panama_native_view import build_view

REPO=os.environ.get('GITHUB_REPOSITORY','CarlosVargasM/DeltaX-EarthEngine')
def gh(*args):
    return subprocess.check_output(['gh',*args],text=True)

def registry(run,site,dest):
    raw=gh('api','--paginate','--slurp',f'repos/{REPO}/actions/runs/{run}/artifacts?per_page=100')
    names=[a['name'] for p in json.loads(raw) for a in p['artifacts'] if not a.get('expired')]
    pat=re.compile(rf'CFD-10m-{site}-dz(15\.0|7\.5|3\.75)-attempt(\d+)-registry')
    candidates=sorted([(float(m.group(1)),-int(m.group(2)),name) for name in names if (m:=pat.fullmatch(name))])
    for dz,attempt,name in candidates:
        root=dest/name
        gh('run','download',str(run),'--repo',REPO,'--name',name,'--dir',str(root))
        dbs=list(root.rglob('registry.sqlite'))
        if len(dbs)!=1:continue
        base=dbs[0].parent
        m=json.loads((base/'source_provenance.json').read_text())
        assert m['territory']==site and float(m['dx_m'])==10 and float(m['dz_m'])==dz
        with sqlite3.connect(dbs[0].resolve().as_uri()+'?mode=ro',uri=True) as con:
            assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            rows=con.execute('SELECT run_id,numerical_acceptance FROM cfd_runs').fetchall()
        if len(rows)!=1 or rows[0][1]!=1:continue
        model_id=rows[0][0]
        manifest=json.loads((base/'runs'/model_id/'manifest.json').read_text())
        assert manifest['run_id']==model_id and manifest['diagnostics']['numerical_acceptance']
        count=manifest['diagnostics']['steps']+1
        prefix=name.removesuffix('-registry')
        return base,prefix,count,dz,model_id
    raise RuntimeError(f'No complete accepted 10 m registry for {site} in run {run}')

def source(run_id,prefix):
    def frames(root,model,assets):
        expected={name:(sha,size) for name,sha,size in assets if name.startswith('frame_') and name.endswith('.npz')}
        ledgers=sorted((root/'checkpoint-index').glob('*.json'))
        assert ledgers,'No checkpoint ledgers'
        count=0;seen=set()
        for ledger in ledgers:
            name=prefix+'-part-'+ledger.stem
            entries=json.loads(ledger.read_text())
            with tempfile.TemporaryDirectory(prefix='cfd-block-') as tmp:
                chunk=Path(tmp)
                gh('run','download',str(run_id),'--repo',REPO,'--name',name,'--dir',tmp)
                matching=list(chunk.rglob('checkpoint-index/'+ledger.name))
                assert len(matching)==1 and matching[0].read_bytes()==ledger.read_bytes(),name
                base=matching[0].parent.parent
                for entry in entries:
                    rel=Path(entry['path'])
                    assert not rel.is_absolute() and '..' not in rel.parts
                    assert rel==Path('runs')/model.name/entry['relative_path']
                    filename=entry['relative_path']
                    assert int(entry['index'])==count and filename not in seen
                    assert expected[filename]==(entry['sha256'],entry['bytes'])
                    path=base/rel
                    with path.open('rb') as f: assert path.stat().st_size==entry['bytes'] and hashlib.file_digest(f,'sha256').hexdigest()==entry['sha256'],str(rel)
                    with np.load(path,allow_pickle=False) as frame: assert np.isclose(float(frame['time_s']),entry['time_s'],rtol=0,atol=1e-12)
                    seen.add(filename);count+=1
                    yield path
            print('CFD_BLOCK_VERIFIED_AND_EXPORTED',name,count,flush=True)
        assert seen==set(expected), 'Missing registered states'
        print('CFD_ALL_RAW_HASHES_VERIFIED',count,flush=True)
    return frames

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--run',type=int,required=True)
    p.add_argument('--site',required=True)
    p.add_argument('--sources',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    root,prefix,count,dz,model_id=registry(a.run,a.site,Path('registry-replay'))
    Path('expected-frames.txt').write_text(str(count))
    selection={'territory':a.site,'archive_run':a.run,'registry':prefix+'-registry','model_run_id':model_id,'dx_m':10,'dz_m':dz,'expected_frames':count}
    Path('archive-selection.json').write_text(json.dumps(selection,indent=2))
    print('CFD_REPLAY_SELECTION',json.dumps(selection),flush=True)
    build_view(root,a.sources,a.out,stream=True,frame_source=source(a.run,prefix))
