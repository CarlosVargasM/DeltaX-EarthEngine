"""Independent USDA WindNinja verification pilot.
Same archived DSM and regional inputs as DeltaX. No fit to DeltaX output.
Homogeneous vegetation classes are sensitivity cases, not mapped land cover.
Input/output wind height is above vegetation per WindNinja CLI; NASA POWER
10 m above ground and DeltaX depth-average are not equivalent observables.
"""
import json, os, shutil, subprocess, hashlib
from pathlib import Path
import numpy as np
import rasterio
from rasterio.warp import reproject, Resampling

src=Path("previous"); out=Path("windninja-momentum-output");out.mkdir(exist_ok=True)
dem=src/"surface_100m.tif"
report=json.loads((src/"report.json").read_text())
exe=shutil.which("WindNinja_cli") or shutil.which("windninja_cli")
if not exe: raise RuntimeError("Official CLI missing")
helptext=subprocess.run([exe,"--help"],capture_output=True,text=True)
(out/"cli-help.txt").write_text(helptext.stdout+helptext.stderr)
h=next(i for i in report["hours"] if i["utc"]==report["date_utc"]+"14")
def execute(case,mesh,veg,h,momentum=False):
    p=out/case;p.mkdir(exist_ok=True)
    opts=dict(num_threads=2,elevation_file=str(dem.resolve()),
        initialization_method="domainAverageInitialization",
        input_speed=h["regional_speed_m_s"],input_speed_units="mps",
        input_direction=h["regional_from_deg"],input_wind_height=10,
        units_input_wind_height="m",output_wind_height=10,
        units_output_wind_height="m",output_speed_units="mps",
        vegetation=veg,mesh_resolution=mesh,units_mesh_resolution="m",
        diurnal_winds="false",write_ascii_output="true",
        ascii_out_resolution=mesh,units_ascii_out_resolution="m",
        output_path=str(p.resolve()))
    if momentum:
        opts["momentum_flag"]="true"
        opts["number_of_iterations"]=300
        opts["turbulence_output_flag"]="true"
        opts["write_goog_output"]="true"
        # Momentum mesh selection is governed by WindNinja, not the ASCII output grid.
        opts.pop("mesh_resolution")
        opts.pop("units_mesh_resolution")
        opts["mesh_choice"]="medium"
    args=[exe]+[f"--{k}={v}" for k,v in opts.items()]
    (p/"inputs.json").write_text(json.dumps(opts,indent=2))
    run=subprocess.run(args,capture_output=True,text=True,timeout=1200)
    (p/"solver.log").write_text(run.stdout+run.stderr)
    if run.returncode: raise RuntimeError(f"{case} failed: {(run.stdout+run.stderr)[-4000:]}")
    vel=list(p.glob("*vel*.asc")); ang=list(p.glob("*ang*.asc"))
    if len(vel)!=1 or len(ang)!=1: raise RuntimeError(f"{case} missing unique velocity/direction grids: {list(p.iterdir())}")
    with rasterio.open(vel[0]) as ds:
        speed=ds.read(1,masked=True); crs=ds.crs; tr=ds.transform
    with rasterio.open(ang[0]) as ds:
        angle=ds.read(1,masked=True)
        if ds.transform!=tr or ds.crs!=crs: raise RuntimeError("Grid mismatch")
    valid=~(np.ma.getmaskarray(speed)|np.ma.getmaskarray(angle)) & np.isfinite(speed.data)&np.isfinite(angle.data)&(speed.data>=0)&(angle.data>=0)&(angle.data<=360)
    if not valid.any() or crs is None: raise RuntimeError("Invalid georeferencing or data")
    # Convert meteorological from-direction to east/north components BEFORE resampling.
    u=np.where(valid,-speed.data*np.sin(np.deg2rad(angle.data)),np.nan)
    v=np.where(valid,-speed.data*np.cos(np.deg2rad(angle.data)),np.nan)
    with rasterio.open(dem) as ref:
        shape=ref.shape; common=[]
        for a in (u,v):
            dst=np.full(shape,np.nan)
            reproject(a,dst,src_transform=tr,src_crs=crs,src_nodata=np.nan,dst_transform=ref.transform,dst_crs=ref.crs,dst_nodata=np.nan,resampling=Resampling.bilinear)
            common.append(dst)
        profile=ref.profile.copy()
    with rasterio.open(p/"wind_common.tif","w",**{**profile,"count":2,"dtype":"float32","nodata":np.nan}) as ds:
        for j,a in enumerate(common,1):ds.write(a.astype("float32"),j)
    s=speed.data[valid]
    return dict(case=case,mesh_m=mesh,vegetation=veg,utc=h["utc"],cells=int(valid.sum()),speed_mean=float(s.mean()),speed_p95=float(np.percentile(s,95)),speed_max=float(s.max())),np.array(common)
def compare(a,b):
    ok=np.isfinite(a).all(axis=0)&np.isfinite(b).all(axis=0)
    if not ok.any():raise RuntimeError("No common grid overlap")
    x=a[:,ok];y=b[:,ok]
    sa=np.linalg.norm(x,axis=0);sb=np.linalg.norm(y,axis=0)
    return dict(common_cells=int(ok.sum()),vector_rmse_mps=float(np.sqrt(np.mean(np.sum((x-y)**2,axis=0)))),speed_bias_mps=float(np.mean(sa-sb)),speed_rmse_mps=float(np.sqrt(np.mean((sa-sb)**2))))

mass_stats,mass=execute("mass_trees_100",100,"trees",h)
momentum_stats,momentum=execute("momentum_trees",100,"trees",h,True)
result=dict(status="PILOT_ONLY",forcing=h,mass=mass_stats,momentum=momentum_stats,
    comparison=compare(momentum,mass),
    limitations=["Same archived DSM and homogeneous trees scenario; not actual mapped vegetation",
        "Output grid 100m; momentum internal mesh is medium setting, not guaranteed identical to mass mesh",
        "300 iteration trial is not a demonstrated converged solution; review solver residuals",
        "10m above vegetation; regional input height mismatch remains",
        "No independent field observations; no alerts or validation claim"])
(out/"report.json").write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
