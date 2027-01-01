"""Viento de las parcelas de San Carlos Dos (SV-05) completas. Mismo método que DeltaX-EarthEngine/cfd/windninja_reference.py: WindNinja 3.13.0.1, relieve Copernicus GLO-30 llevado a 100 m, malla de 100 m,
viento regional horario de NASA POWER a 10 m y salida a 10 m sobre la vegetación. La simulación del repositorio cubre una ventana de 16 x 16 km; aquí se calculan las demás ventanas de la misma cuadrícula que tocan parcelas,
con 2 km de margen que se descarta. Cada ventana usa el viento regional de su centro. No hay anemómetros: es una simulación sin validar en campo.
Uso: viento_completo.py <carpeta> <WindNinja_cli> [horas UTC separadas por coma] -> <carpeta>/r-<ventana>-<caso>-<hora>.npz y ventanas.json"""
import json,math,os,subprocess,sys,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np,rasterio,requests,shapely
from rasterio.transform import from_origin
from rasterio.warp import Resampling,reproject
from pyproj import Transformer
R=Path(__file__).resolve().parents[1]; W=Path(sys.argv[1]); EXE=sys.argv[2]; AM={**os.environ,**{k:str(Path(EXE).resolve().parents[1]/'share'/v) for k,v in(('PROJ_DATA','proj'),('PROJ_LIB','proj'),('GDAL_DATA','gdal'),('WINDNINJA_DATA','windninja'))}}; HS=(sys.argv[3] if len(sys.argv)>3 else '14').split(','); W.mkdir(exist_ok=True,parents=True); CRS='EPSG:32616'; X0,Y1=362455.95254518715,1530805.7521506397; L=16000; MG=2000; DIA='20251201'
g=json.loads((R/'fuentes/datos.json').read_text())['geometry']['SV-05']; a,b,c,d=g['bounds']; m=max(c-a,d-b)/25000; T=Transformer.from_crs(4326,CRS,always_xy=True); I=Transformer.from_crs(CRS,4326,always_xy=True)
POL=[shapely.Polygon([T.transform(a+x*m,d-y*m) for x,y in r[0]],[[T.transform(a+x*m,d-y*m) for x,y in q] for q in r[1:]]).buffer(0) for r in g['rings']]
V={}
for p in POL:
    x0,y0,x1,y1=p.bounds
    for i in range(math.floor((x0-X0)/L),math.floor((x1-X0)/L)+1):
        for j in range(math.floor((Y1-y1)/L),math.floor((Y1-y0)/L)+1):
            s=p.intersection(shapely.box(X0+i*L,Y1-(j+1)*L,X0+(i+1)*L,Y1-j*L)).area
            if s>0: V[i,j]=V.get((i,j),0)+s/1e4
def dem(f,x,y,n):
    if f.exists(): return
    t=from_origin(x,y,100,100); z=np.full((n,n),np.nan,'float32'); w,s=I.transform(x-3000,y-n*100-3000); e,o=I.transform(x+n*100+3000,y+3000)
    for la in range(math.floor(s),math.floor(o)+1):
        for lo in range(math.floor(w),math.floor(e)+1):
            k=f'Copernicus_DSM_COG_10_N{la:02d}_00_W{-lo:03d}_00_DEM'; h=np.full((n,n),np.nan,'float32')
            with rasterio.open(f'/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{k}/{k}.tif') as q:
                wi=q.window(max(w,q.bounds.left),max(s,q.bounds.bottom),min(e,q.bounds.right),min(o,q.bounds.top)).round_offsets().round_lengths(); reproject(q.read(1,window=wi),h,src_transform=q.window_transform(wi),src_crs=q.crs,dst_transform=t,dst_crs=CRS,src_nodata=q.nodata,dst_nodata=np.nan,resampling=Resampling.average)
            z=np.where(np.isfinite(z),z,h)
    assert np.isfinite(z).all(),(f,np.isnan(z).sum())
    with rasterio.open(f,'w',driver='GTiff',height=n,width=n,count=1,dtype='float32',crs=CRS,transform=t,nodata=-9999) as q: q.write(z,1)
def viento(x,y,f):
    if not f.exists():
        lo,la=I.transform(x,y); r=requests.get('https://power.larc.nasa.gov/api/temporal/hourly/point',params={'parameters':'WS10M,WD10M','community':'RE','longitude':round(lo,6),'latitude':round(la,6),'start':DIA,'end':DIA,'format':'JSON','time-standard':'UTC'},timeout=60); r.raise_for_status(); f.write_text(r.text)
    q=json.loads(f.read_text())['properties']['parameter']; return q['WS10M'],q['WD10M']
def corre(n,tif,caso,veg,malla,h,sp,di,rec):
    o=W/f'r-{n}-{caso}-{h}.npz'
    if o.exists(): return n,caso,h,0
    t=time.time(); p=W/f'tmp-{n}-{caso}-{h}'; p.mkdir(exist_ok=True); K=dict(num_threads=1,elevation_file=str(tif),initialization_method='domainAverageInitialization',input_speed=sp,input_speed_units='mps',input_direction=di,input_wind_height=10,units_input_wind_height='m',output_wind_height=10,units_output_wind_height='m',output_speed_units='mps',vegetation=veg,mesh_resolution=malla,units_mesh_resolution='m',diurnal_winds='false',write_ascii_output='true',ascii_out_resolution=malla,units_ascii_out_resolution='m',output_path=str(p))
    q=subprocess.run([EXE]+[f'--{k}={v}' for k,v in K.items()],capture_output=True,text=True,timeout=600,env=AM); assert q.returncode==0,(n,caso,q.stdout[-600:],q.stderr[-400:])
    ve,an=[next(p.glob(z)) for z in('*vel*.asc','*ang*.asc')]
    with rasterio.open(ve) as q: s=q.read(1,masked=True).filled(np.nan); tr=q.transform
    with rasterio.open(an) as q: k=q.read(1,masked=True).filled(np.nan)
    u,v=-s*np.sin(np.deg2rad(k)),-s*np.cos(np.deg2rad(k)); G=[]
    with rasterio.open(tif) as q: sh,tt=q.shape,q.transform
    for z in(u,v):
        w=np.full(sh,np.nan); reproject(z,w,src_transform=tr,src_crs=CRS,src_nodata=np.nan,dst_transform=tt,dst_crs=CRS,dst_nodata=np.nan,resampling=Resampling.bilinear); G.append(w[rec:sh[0]-rec,rec:sh[1]-rec] if rec else w)
    np.savez_compressed(o,uv=np.array(G,'float32')); [z.unlink() for z in p.iterdir()]; p.rmdir(); return n,caso,h,round(time.time()-t,1)
J=[]; VT={}
def prep(k):
    (i,j),ha=k; n=f'{i}_{j}'; x,y=X0+i*L,Y1-j*L; f=W/f'dem-{n}.tif'; dem(f,x-MG,y+MG,(L+2*MG)//100); return n,f,viento(x+L/2,y-L/2,W/f'power-{n}.json'),ha
with ThreadPoolExecutor(4) as e: Z=list(e.map(prep,sorted(V.items())))
dem(W/'dem-original.tif',X0,Y1,160); oh=json.loads((W/'power-0_0.json').read_text())['properties']['parameter']
for h in HS:
    if h=='14': J+=[('original',W/'dem-original.tif',c,v,r,h,5.36,22.6,0) for c,v,r in(('trees_100','trees',100),('trees_50','trees',50))]
    for n,f,(ws,wd),ha in Z:
        for c,v,r in([('trees_200','trees',200),('trees_100','trees',100),('trees_50','trees',50),('brush_100','brush',100),('grass_100','grass',100)] if h=='14' else [('trees_100','trees',100)]): J.append((n,f,c,v,r,h,ws[DIA+h],wd[DIA+h],MG//100))
(W/'ventanas.json').write_text(json.dumps({n:{'ha':round(ha,1),'regional':{h:[ws[DIA+h],wd[DIA+h]] for h in(f'{q:02d}' for q in range(24))}} for n,f,(ws,wd),ha in Z})); print(len(Z),'ventanas',{n:(round(ha,1),ws[DIA+'14'],wd[DIA+'14']) for n,f,(ws,wd),ha in Z},round(sum(V.values()),1),'ha',len(J),'corridas',flush=True)
with ThreadPoolExecutor(3) as e:
    for q in e.map(lambda z:corre(*z),J): print(q,flush=True)
