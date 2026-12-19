"""Audit independently archived CFD refinements without rerunning the solver.
Uses the durable ledgers, SQL registry, final metrics and Actions artifact metadata.
Raw NPZ verification and browser replay remain a separate stage.
"""
import os,json,sqlite3,subprocess,re
from pathlib import Path
import numpy as np
from panama_cfd_integrated import comparison

REPO=os.environ['GITHUB_REPOSITORY']
RUN=int(os.environ['RUN'])
SITE=os.environ['SITE']
ROOT=Path('audit')
ROOT.mkdir(exist_ok=True)
def gh(*args):
    return subprocess.check_output(['gh',*args],text=True)

def list_artifacts(run):
    raw=gh('api','--paginate','--slurp',f'repos/{REPO}/actions/runs/{run}/artifacts?per_page=100')
    return [a for page in json.loads(raw) for a in page['artifacts'] if not a['expired']]

def audit_trial(run,dz):
    artifacts=list_artifacts(run)
    pattern=re.compile(rf'CFD-10m-{SITE}-dz{re.escape(dz)}-attempt(\d+)-registry')
    registries=sorted([(int(m.group(1)),a) for a in artifacts if (m:=pattern.fullmatch(a['name']))],key=lambda x:x[0],reverse=True)
    if not registries: return {'dz_m':float(dz),'status':'registry_missing','workflow_run':run},None
    attempt,registry=registries[0]
    dest=ROOT/('dz_'+dz)
    gh('run','download',str(run),'--repo',REPO,'--name',registry['name'],'--dir',str(dest))
    sql=list(dest.rglob('registry.sqlite'))
    if len(sql)!=1: return {'dz_m':float(dz),'status':'incomplete_registry','workflow_run':run},None
    root=sql[0].parent
    meta=json.loads((root/'source_provenance.json').read_text())
    assert meta['territory']==SITE and float(meta['dx_m'])==10 and float(meta['dz_m'])==float(dz)
    with sqlite3.connect(sql[0].resolve().as_uri()+'?mode=ro',uri=True) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        run_id,accepted=db.execute('SELECT run_id,numerical_acceptance FROM cfd_runs').fetchone()
        registered={a:(sha,size) for a,sha,size in db.execute('SELECT relative_path,sha256,bytes FROM cfd_run_assets WHERE run_id=?',(run_id,))}
    manifest=json.loads((root/'runs'/run_id/'manifest.json').read_text())
    assert manifest['run_id']==run_id
    assert {a['relative_path']:(a['sha256'],a['bytes']) for a in manifest['assets']}==registered
    exp=manifest['diagnostics']['steps']+1
    prefix=registry['name'].removesuffix('-registry')
    chunks={a['name']:a for a in artifacts if a['name'].startswith(prefix+'-part-')}
    received={}
    for ledger in sorted((root/'checkpoint-index').glob('*.json')):
        artifact_name=prefix+'-part-'+ledger.stem
        assert artifact_name in chunks,artifact_name
        for f in json.loads(ledger.read_text()):
            index=int(f['index'])
            assert index not in received
            assert f['relative_path']==f'frame_{index:09d}.npz'
            assert registered[f['relative_path']]==(f['sha256'],f['bytes'])
            received[index]=f
    assert sorted(received)==list(range(exp)),(len(received),exp)
    times=[received[i]['time_s'] for i in range(exp)]
    assert np.isfinite(times).all() and np.all(np.diff(times)>0)
    assert np.isclose(times[0],0) and np.isclose(times[-1],manifest['diagnostics']['simulated_seconds'])
    with np.load(root/'final_metrics.npz',allow_pickle=False) as f:
        metrics={k:f[k].copy() for k in f.files}
    result={'dz_m':float(dz),'status':'archive_index_complete' if accepted else 'numerical_rejection','workflow_run':run,'run_id':run_id,'registered_states':exp,'ledger_states':len(received),'durable_chunks':len(chunks),'raw_bytes':sum(v[1] for k,v in registered.items() if k.startswith('frame_')),'diagnostics':manifest['diagnostics'],'byte_hash_verification':'ledger vs SQL manifest; raw files to verify in replay'}
    return result,metrics if accepted else None

results=[];previous=None
for dz in ('15.0','7.5','3.75'):
    run=50429874666 if SITE=='PA-ANCON-01' and dz=='15.0' else RUN
    try:
        result,metrics=audit_trial(run,dz)
        if metrics is not None and previous is not None:
            previous_dz,previous_metrics=previous
            result['comparison_with_dz_m']=previous_dz
            result['relative_rms_comparison']=comparison(previous_metrics,metrics)
        if metrics is not None:previous=(float(dz),metrics)
        else:previous=None
    except Exception as exc:
        result={'dz_m':float(dz),'status':'audit_failed','workflow_run':run,'error':str(exc)}
        previous=None
    results.append(result)
report={'territory':SITE,'horizontal_m':10,'trials':results,'all_registries_complete':all(r['status']=='archive_index_complete' for r in results),'method':'Independent archive index and final-field comparison. No added convergence threshold; not field validation. Raw NPZ hashes and full replay still require verification.'}
(ROOT/'convergence-audit.json').write_text(json.dumps(report,indent=2,allow_nan=False))
print('CFD_CONVERGENCE_AUDIT',json.dumps(report),flush=True)
