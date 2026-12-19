"""Recover missing 10 m Panama CFD trials with full-step durable archives.
Physics and numerical diagnostics are provided by the pinned shared CFD runtime.
No satellite calls and no changes to the shared solver.
"""
import argparse, datetime, hashlib, json, os, sqlite3, uuid
from pathlib import Path
import numpy as np
from panama_cfd_integrated import prepare, final_metrics
import runtime

def write_json(path,value):
    path.write_text(json.dumps(value,indent=2,allow_nan=False))

def recover(root,territory,dz,out,ready):
    cfg,meta,geom,inside,layers=prepare(root,territory,dz)
    out.mkdir(parents=True,exist_ok=False)
    ready.mkdir(parents=True,exist_ok=True)
    meta['recovery_archive']='Full numerical snapshots uploaded incrementally; independent trial.'
    meta['shared_runtime_revision']=os.environ.get('CFD_REVISION','local')
    meta['runtime_resource_guard']=os.environ.get('CFD_RESOURCE_GUARD','original')
    write_json(out/'source_provenance.json',meta)
    np.savez_compressed(out/'archived_layers.npz',inside=inside,**layers)
    print('TERRITORY_INPUT',territory,'dx',cfg['dx'],'dz',dz,'grid',meta['grid_shape'],flush=True)
    model=runtime.model_from_config(cfg)
    initial=model.total_water_mass()
    air,water=runtime.seeds(model)
    run_id=str(uuid.uuid4())
    run=out/'runs'/run_id
    run.mkdir(parents=True)
    assets=[]
    seconds=30.0  # Same archived 30 s experimental case, not a global solver limit.
    def asset(p):
        with p.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
        rec={'relative_path':p.name,'sha256':digest,'bytes':p.stat().st_size}
        assets.append(rec)
        return rec
    def frame(index):
        p=run/f'frame_{index:09d}.npz'
        tmp=p.with_name(p.stem+'.tmp.npz')
        runtime.snapshot(model,tmp)
        tmp.replace(p)
        rec=asset(p)
        if seconds-model.time<=1e-9:
            np.savez_compressed(out/'final_metrics.npz',**final_metrics(p,inside))
        marker=ready/f'{index:09d}.json'
        partial=marker.with_suffix('.tmp')
        write_json(partial,{'index':index,'time_s':float(model.time),'file':str(p.resolve()),**rec})
        partial.replace(marker)
        print('CFD_STATE_SAVED',index,float(model.time),rec['bytes'],flush=True)
    steps=0
    frame(steps)
    while seconds-model.time>1e-9:
        model.step(min(.2,.8*model.stable_dt(),seconds-model.time))
        air.advance(model);water.advance(model);steps+=1
        frame(steps)
    pathlines=run/'pathlines.npz'
    np.savez_compressed(pathlines,time_s=np.array([v[0] for v in air.history]),air_xyz_m=np.array([v[1] for v in air.history]),water_xyz_m=np.array([v[1] for v in water.history]))
    asset(pathlines)
    fields=(model.u,model.v,model.w,model.h,model.pressure,model.temperature,model.vapor,model.cloud,model.rain,model.aerosol)
    report=dict(steps=steps,simulated_seconds=model.time,water_mass_relative_error=abs(model.total_water_mass()-initial)/max(initial,1.),max_divergence_s_inv=float(np.max(np.abs(model.divergence()))),min_depth_m=float(model.h.min()),all_fields_finite=all(np.isfinite(f).all() for f in fields))
    report['numerical_acceptance']=bool(report['all_fields_finite'] and report['min_depth_m']>=-1e-12 and report['water_mass_relative_error']<1e-10 and report['max_divergence_s_inv']<1e-8)
    manifest=dict(schema='deltax.cfd.run.v1',run_id=run_id,created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),scenario_id=cfg['scenario_id'],scenario_kind=cfg['kind'],source_revision=meta['shared_runtime_revision'],physical_validation='controlled numerical model; not operationally validated',axes='air arrays z,y,x; velocity components x,y,z; water arrays y,x; coordinates local Cartesian metres',diagnostics=report,assets=assets)
    write_json(run/'manifest.json',manifest)
    with sqlite3.connect(out/'registry.sqlite') as con:
        con.executescript((runtime.ROOT/'sql/001_cfd_runs.sql').read_text())
        con.execute('INSERT INTO cfd_runs VALUES(?,?,?,?,?,?,?,?,?)',(run_id,manifest['created_utc'],cfg['scenario_id'],cfg['kind'],manifest['source_revision'],model.time,int(report['numerical_acceptance']),json.dumps(cfg,allow_nan=False),json.dumps(report,allow_nan=False)))
        con.executemany('INSERT INTO cfd_run_assets VALUES(?,?,?,?)',[(run_id,f['relative_path'],f['sha256'],f['bytes']) for f in assets])
        assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    print('CFD_DIAGNOSTICS',json.dumps(report),flush=True)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--territory',choices=['PA-ANCON-01','PA-PNM-01'],required=True)
    p.add_argument('--dz',type=float,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--ready',type=Path,required=True)
    a=p.parse_args()
    result=recover(a.root,a.territory,a.dz,a.out,a.ready)
    raise SystemExit(0 if result['numerical_acceptance'] else 2)
