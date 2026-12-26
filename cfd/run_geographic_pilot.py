"""Download public geographic inputs and run a diagnostic wind model.
The 16 km window is provisional, not a verified cooperative boundary.
NASA POWER is coarse reanalysis, not a local anemometer.
Copernicus GLO-30 is a surface model (DSM), not bare-earth terrain.
"""
import json, math, hashlib
from pathlib import Path
import numpy as np
import requests
import rasterio
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.transform import from_origin
from pyproj import Transformer
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

MASTER_URL = 'https://raw.githubusercontent.com/CarlosVargasM/DeltaX-MRV/main/engine/DeltaX-Master-Cooperatives.json'
COOPERATIVE_ID = None  # Set from the command line; any cooperative of the master.

def master_reference():
    response = requests.get(MASTER_URL, timeout=30)
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or sum(r.get('id') == COOPERATIVE_ID for r in rows if isinstance(r, dict)) != 1:
        raise ValueError('Invalid DeltaX cooperative master')
    cooperative, = (r for r in rows if isinstance(r, dict) and r.get('id') == COOPERATIVE_ID)
    geo = requests.get(MASTER_URL.replace('DeltaX-Master-Cooperatives.json','DeltaX-Master-Geometries.json'), timeout=30)
    geo.raise_for_status()
    record = geo.json()['cooperatives'][COOPERATIVE_ID]
    if record['cooperative_id'] != COOPERATIVE_ID or record['target_ha'] != cooperative['reported_area_ha']:
        raise ValueError('Geometry reference mismatch')
    ref = record['reference']
    lat, lon = ref['lat'], ref['lon']
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (lat, lon)) or not (-90 < lat < 90 and -180 <= lon <= 180):
        raise ValueError('Invalid cooperative reference coordinates')
    return lat, lon, hashlib.sha256(response.content).hexdigest()

def gee_script():
    """Generate a fresh standalone Earth Engine Code Editor script from the master."""
    lat, lon, digest = master_reference()
    properties = json.dumps(dict(id=COOPERATIVE_ID, lat=lat, lon=lon), allow_nan=False)
    template = Path(__file__).with_name('territory-inputs.gee.js').read_text(encoding='utf-8')
    return ('// DeltaX master SHA-256: ' + digest + '\n'
            + 'var masterCooperatives = ee.FeatureCollection([ee.Feature(null, '
            + properties + ')]);\n' + template)
DATE='20251201'
def dem_urls(west,south,east,north):
    """One-degree Copernicus tiles that cover the window."""
    urls=[]
    for lat in range(math.floor(south),math.floor(north)+1):
        for lon in range(math.floor(west),math.floor(east)+1):
            tile=f"Copernicus_DSM_COG_10_{'N' if lat>=0 else 'S'}{abs(lat):02d}_00_{'E' if lon>=0 else 'W'}{abs(lon):03d}_00_DEM"
            urls.append(f'https://copernicus-dem-30m.s3.amazonaws.com/{tile}/{tile}.tif')
    return urls
NASA_URL='https://power.larc.nasa.gov/api/temporal/hourly/point'
def get(url, **kwargs):
    r=requests.get(url,timeout=(15,120),**kwargs)
    r.raise_for_status()
    return r
def solve(z,dx,east,north,depth=150.):
    n,m=z.shape; ids=np.arange(n*m).reshape(n,m)
    h=depth+z.max()-z
    hx=(h[:,:-1]+h[:,1:])/2; hy=(h[:-1,:]+h[1:,:])/2
    qx=np.empty((n,m+1)); qy=np.empty((n+1,m))
    qx[:,0]=qx[:,-1]=depth*east; qy[0,:]=qy[-1,:]=-depth*north
    qx[:,1:-1]=hx*east; qy[1:-1,:]=-hy*north
    def div(): return (np.diff(qx,axis=1)+np.diff(qy,axis=0))/dx
    a=np.r_[ids[:,:-1].ravel(),ids[:-1,:].ravel()]
    b=np.r_[ids[:,1:].ravel(),ids[1:,:].ravel()]
    w=np.r_[hx.ravel(),hy.ravel()]/dx**2
    mat=coo_matrix((np.r_[w,w,-w,-w],(np.r_[a,b,a,b],np.r_[a,b,b,a])),shape=(n*m,n*m)).tocsr()
    rhs=-div().ravel(); p=np.zeros(n*m); p[1:]=spsolve(mat[1:,1:],rhs[1:]); p=p.reshape(n,m)
    qx[:,1:-1]-=hx*np.diff(p,axis=1)/dx; qy[1:-1,:]-=hy*np.diff(p,axis=0)/dx
    residual=float(np.sqrt(np.mean(div()**2)))
    if not np.isfinite(residual) or residual>1e-8: raise RuntimeError('Mass correction failed')
    return (qx[:,1:]+qx[:,:-1])/(2*h),-(qy[1:,:]+qy[:-1,:])/(2*h),residual

def main():
    LAT,LON,master_digest=master_reference()
    out=Path('cfd-output');out.mkdir(exist_ok=True)
    # Check numeric core before contacting external data.
    flat=np.zeros((12,12));u,v,r=solve(flat,100,1,0)
    assert np.max(abs(u-1))<1e-10 and np.max(abs(v))<1e-10
    response=get(NASA_URL,params={'parameters':'WS10M,WD10M','community':'RE','longitude':LON,'latitude':LAT,'start':DATE,'end':DATE,'format':'JSON','time-standard':'UTC'})
    weather=response.json();(out/'nasa_power_raw.json').write_text(json.dumps(weather,indent=2))
    params=weather['properties']['parameter']
    # Full rectangular 16 km computational window at 100 m model resolution.
    dx=100.;n=160;epsg=(32600 if LAT>=0 else 32700)+int((LON+180)//6)+1
    cx,cy=Transformer.from_crs(4326,epsg,always_xy=True).transform(LON,LAT)
    crs=f'EPSG:{epsg}';transform=from_origin(cx-8000,cy+8000,dx,dx)
    z=np.full((n,n),np.nan)
    sources=[]
    for number,url in enumerate(dem_urls(*transform_bounds(crs,4326,cx-8000,cy-8000,cx+8000,cy+8000))):
        raw=get(url).content;tile=out/f'source_dsm_{number}.tif';tile.write_bytes(raw)
        sources.append({'url':url,'sha256':hashlib.sha256(raw).hexdigest()})
        part=np.full((n,n),np.nan)
        with rasterio.open(tile) as ds:
            reproject(rasterio.band(ds,1),part,src_transform=ds.transform,src_crs=ds.crs,src_nodata=ds.nodata,dst_transform=transform,dst_crs=crs,dst_nodata=np.nan,resampling=Resampling.average)
        z=np.where(np.isfinite(z),z,part)
    if not np.isfinite(z).all(): raise RuntimeError('Incomplete DSM; no fabricated pixels')
    profile=dict(driver='GTiff',height=n,width=n,count=1,dtype='float32',crs=crs,transform=transform,compress='deflate')
    with rasterio.open(out/'surface_100m.tif','w',**profile) as ds: ds.write(z.astype('float32'),1)
    # Diagnostic model is linear in imposed wind: solve two basis fields.
    eu,ev,re=solve(z,dx,1,0);nu,nv,rn=solve(z,dx,0,1)
    hours=[]
    for key in sorted(params['WS10M']):
        s=params['WS10M'][key]; d=params['WD10M'].get(key)
        if s is None or d is None or not np.isfinite([s,d]).all() or s<0 or not 0<=d<=360: continue
        east=-s*math.sin(math.radians(d));north=-s*math.cos(math.radians(d))
        u=east*eu+north*nu;v=east*ev+north*nv; speed=np.hypot(u,v)
        with rasterio.open(out/f'wind_{key}_UTC.tif','w',**{**profile,'count':3}) as ds:
            for i,(arr,label) in enumerate(((u,'east_m_s'),(v,'north_m_s'),(speed,'speed_m_s')),1):
                ds.write(arr.astype('float32'),i);ds.set_band_description(i,label)
        hours.append(dict(utc=key,regional_speed_m_s=s,regional_from_deg=d,model_speed_min=float(speed.min()),model_speed_max=float(speed.max()),model_speed_mean=float(speed.mean())))
    if len(hours)!=24: raise RuntimeError(f'Expected 24 complete hourly records; got {len(hours)}')
    result=dict(status='DIAGNOSTIC_ONLY',date_utc=DATE,reference=[LAT,LON],cooperative_id=COOPERATIVE_ID,master_sha256=master_digest,boundary='Unverified, provisional computational extent only',domain_km=[16,16],grid=[n,n],resolution_m=dx,crs=crs,source_dsm=sources,dsm_elevation_min_m=float(z.min()),dsm_elevation_max_m=float(z.max()),weather_url=response.url,weather_grid_location=weather.get('geometry'),basis_mass_residual=[re,rn],depth_above_max_dsm_m=150,limitations=['Regional wind forcing is coarse MERRA-2 reanalysis, not a local observation','DSM includes vegetation and structures; not explicit canopy/building aerodynamics','Diagnostic depth-integrated model; not 3D CFD or a validated wind forecast'],hours=hours)
    (out/'report.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--gee-script',action='store_true',help='Print a fresh standalone GEE script without running CFD')
    parser.add_argument('--territory',required=True,help='Cooperative of the DeltaX master')
    parser.add_argument('--date',default=DATE,help='Day to analyse, YYYYMMDD')
    args=parser.parse_args()
    COOPERATIVE_ID,DATE=args.territory,args.date
    if args.gee_script:
        print(gee_script())
    else:
        main()
