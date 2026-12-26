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

src=Path("previous"); out=Path("windninja-output");out.mkdir(exist_ok=True)
dem=src/"surface_100m.tif"
report=json.loads((src/"report.json").read_text())
exe=shutil.which("WindNinja_cli") or shutil.which("windninja_cli")
if not exe: raise RuntimeError("Official CLI missing")
helptext=subprocess.run([exe,"--help"],capture_output=True,text=True)
(out/"cli-help.txt").write_text(helptext.stdout+helptext.stderr)
h=next(i for i in report["hours"] if i["utc"]==report["date_utc"]+"14")
def execute(case,mesh,veg,h):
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
    args=[exe]+[f"--{k}={v}" for k,v in opts.items()]
    (p/"inputs.json").write_text(json.dumps(opts,indent=2))
    run=subprocess.run(args,capture_output=True,text=True,timeout=300)
    (p/"solver.log").write_text(run.stdout+run.stderr)
    if run.returncode: raise RuntimeError(f"{case} failed: {run.stderr[-2000:]}")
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
cases={};stats=[]
for case,mesh,veg in [("trees_200",200,"trees"),("trees_100",100,"trees"),("trees_50",50,"trees"),("brush_100",100,"brush"),("grass_100",100,"grass")]:
    row,grid=execute(case,mesh,veg,h);stats.append(row);cases[case]=grid
# Intermodel differences are descriptive, NOT validation: different vertical quantities.
with rasterio.open(src/f"wind_{h['utc']}_UTC.tif") as ds:
    dx=ds.read([1,2],masked=True).filled(np.nan)
    with rasterio.open(dem) as ref:
        if ds.crs!=ref.crs or ds.transform!=ref.transform or ds.shape!=ref.shape:raise RuntimeError("DeltaX grid differs")
result=dict(status="PILOT_ONLY",source_dem_sha256=hashlib.sha256(dem.read_bytes()).hexdigest(),forcing=h,results=stats,
    mesh_sensitivity={"200_vs_100":compare(cases["trees_200"],cases["trees_100"]),"100_vs_50":compare(cases["trees_100"],cases["trees_50"])},
    vegetation_sensitivity={"trees_vs_grass":compare(cases["trees_100"],cases["grass_100"]),"trees_vs_brush":compare(cases["trees_100"],cases["brush_100"])},
    comparison_original_depth_averaged_DeltaX=compare(cases["trees_100"],dx),
    limitations=["Same 100 m archived DSM; 50 m mesh does not add terrain information","Homogeneous vegetation hypotheses, not mapped","10 m above vegetation differs from NASA 10 m above ground and DeltaX depth average","No GCI claim or field validation","Mass solver unless installed CLI explicitly enables momentum; this script does not enable momentum","Original archived DeltaX, not corrected V2"])
(out/"report.json").write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
