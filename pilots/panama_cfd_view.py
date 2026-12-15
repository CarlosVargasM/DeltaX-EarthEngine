"""Read archived EarthEngine SQL, run shared CFD and create a self-contained 3D view.
No GEE calls or writes to source databases. First territorial pilot, not a forecast.
"""
import argparse, json, sqlite3, hashlib
from pathlib import Path
import numpy as np
from scipy.interpolate import griddata, RegularGridInterpolator
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform
from shapely import contains_xy
import plotly.graph_objects as go
from runtime import execute

TID='PA-PNM-01'
NAME='Parque Natural Metropolitano'
CRS='EPSG:32617'

def open_db(path):
    c=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('invalid source SQL')
    return c

def records(c,band,asset=None):
    q="""SELECT o.asset,o.col,o.row,o.value,g.crs,g.transform FROM observation o
      JOIN grid g ON g.id=o.grid JOIN progress p ON p.territory=o.territory AND p.source=o.source AND p.asset=o.asset AND p.band=o.band
      WHERE o.territory=? AND o.band=? AND o.valid=1 AND p.status='done'"""
    args=[TID,band]
    if asset is not None: q+=' AND o.asset=?';args.append(asset)
    return c.execute(q,args).fetchall()

def points(rows):
    groups={}
    for asset,col,row,val,crs,aff in rows:
        groups.setdefault((crs,aff),[]).append((col+.5,row+.5,val))
    out=[]
    for (crs,aff),r in groups.items():
        a,b,c,d,e,f=json.loads(aff)
        i,j,v=np.array(r,float).T
        x,y=Transformer.from_crs(crs,CRS,always_xy=True).transform(a*i+b*j+c,d*i+e*j+f)
        out.extend(zip(x,y,v))
    arr=np.array(out,float)
    if len(arr)<1 or not np.isfinite(arr).all(): raise ValueError('no finite valid observations')
    return arr

def load(dem,met):
    with open_db(dem) as c:
        g=shape(json.loads(c.execute('SELECT geometry FROM territory WHERE id=?',(TID,)).fetchone()[0]))
        b=c.execute("SELECT DISTINCT band FROM observation WHERE territory=? AND valid=1",(TID,)).fetchall()
        names=[r[0] for r in b];band=next((n for n in ('DEM','elevation','AVE_DSM') if n in names),None)
        if band is None: raise ValueError('no elevation band: '+str(names))
        raw=records(c,band);p=points(raw)
        assets=sorted(set(r[0] for r in raw))
    with open_db(met) as c:
        bands=['u_component_of_wind_10m','v_component_of_wind_10m','temperature_2m','dewpoint_temperature_2m']
        q="""SELECT o.asset FROM observation o JOIN progress p ON p.territory=o.territory AND p.source=o.source AND p.asset=o.asset AND p.band=o.band JOIN acquisition a ON a.source=o.source AND a.asset=o.asset WHERE o.territory=? AND o.valid=1 AND p.status='done' AND o.band IN (?,?,?,?) GROUP BY o.asset HAVING COUNT(DISTINCT o.band)=4 ORDER BY MAX(CAST(a.stamp AS INTEGER)) DESC LIMIT 1"""
        result=c.execute(q,[TID,*bands]).fetchone()
        if not result: raise ValueError('No common valid ERA5-Land observation for wind, temperature, dew point')
        asset=result[0]
        date=c.execute('SELECT stamp FROM acquisition WHERE asset=?',(asset,)).fetchone()[0]
        values={b:points(records(c,b,asset)) for b in bands}
    geom=transform(Transformer.from_crs('EPSG:4326',CRS,always_xy=True).transform,g)
    x0,y0,x1,y1=geom.bounds; dx=60.;dz=15.
    x=np.arange(x0+dx/2,x1+dx/2,dx);y=np.arange(y0+dx/2,y1+dx/2,dx)
    xx,yy=np.meshgrid(x,y)
    linear=griddata(p[:,:2],p[:,2],(xx,yy),method='linear')
    nearest=griddata(p[:,:2],p[:,2],(xx,yy),method='nearest')
    # Extend the nearest boundary elevation where archives have no samples.
    bed=np.where(np.isfinite(linear),linear,nearest)
    inside=contains_xy(geom,xx,yy)
    if not inside.any(): raise ValueError('no territory cells')
    base=float(bed.min()); z=bed-base
    # Coarse ERA5 forcing at territory scale, not a local wind measurement.
    u,v,t,td=[float(np.mean(values[b][:,2])) for b in bands]
    if not 180<t<350 or not 180<td<350: raise ValueError('temperature outside model range')
    e=611.2*np.exp(17.67*(td-273.15)/(td-29.65)); vapor=float(.622*e/(101325-e))
    nz=int(np.ceil(z.max()/dz))+9
    cfg=dict(scenario_id=TID,kind='territorial_input',bed=z.tolist(),depth=np.zeros_like(z).tolist(),dx=dx,dz=dz,nz=nz,periodic=[True,True],wind=[u,v],temperature=t,vapor=vapor)
    meta=dict(territory=TID,dem_assets=assets,dem_band=band,dem_sha256=hashlib.sha256(dem.read_bytes()).hexdigest(),era5_asset=asset,era5_stamp_ms=date,era5_sha256=hashlib.sha256(met.read_bytes()).hexdigest(),era5_u_m_s=u,era5_v_m_s=v,temperature_K=t,dewpoint_K=td,terrain_samples=len(p),grid_crs=CRS,origin_easting=float(x[0]-dx/2),origin_northing=float(y[0]-dx/2),elevation_offset_m=base,dx_m=dx,dz_m=dz,grid_shape=[nz,len(y),len(x)],outside_territory_cells=int((~inside).sum()),nearest_filled_cells=int((~np.isfinite(linear)).sum()),limits='Coarse uniform ERA5 forcing; periodic boundaries; rectangular domain extends terrain outside polygon by nearest data where needed; no observed water depth, so dry initial state; no forecast or physical validation.')
    return cfg,meta,geom,inside

def lines(frame):
    bed=frame['bed_m']; nz,ny,nx=frame['air_mask'].shape; dx=float(frame['dx_m']);dz=float(frame['dz_m'])
    field=frame['wind_velocity_m_s'];mask=frame['air_mask']
    interp=RegularGridInterpolator(((np.arange(nz)+.5)*dz,(np.arange(ny)+.5)*dx,(np.arange(nx)+.5)*dx),np.moveaxis(field,0,-1),bounds_error=False,fill_value=np.nan)
    fluid=RegularGridInterpolator(((np.arange(nz)+.5)*dz,(np.arange(ny)+.5)*dx,(np.arange(nx)+.5)*dx),mask.astype(float),bounds_error=False,fill_value=0)
    xs=[];ys=[];zs=[];speeds=[]
    def sample(p):
        if float(fluid(p[::-1]).item())<.999: return None
        v=interp(p[::-1]).reshape(3);s=np.linalg.norm(v)
        if not np.isfinite(s) or s<1e-5:return None
        return v,s
    for j in range(1,ny-1,3):
        for i in range(1,nx-1,4):
            for agl in (25.,65.,110.):
                p=np.array([(i+.5)*dx,(j+.5)*dx,bed[j,i]+agl])
                for k in range(65):
                    a=sample(p)
                    if a is None:break
                    v,s=a; xs.append(float(p[0]));ys.append(float(p[1]));zs.append(float(p[2]));speeds.append(float(s))
                    ds=dx*.22; b=sample(p+ds*.5*v/s)
                    if b is None:break
                    p=p+ds*b[0]/b[1]
                xs.append(None);ys.append(None);zs.append(None);speeds.append(0.)
    return xs,ys,zs,speeds

def visualize(run,meta,geom,inside,out):
    paths=sorted(run.glob('frame_*.npz'))
    arrays=[np.load(p) for p in paths]
    a=arrays[0];bed=a['bed_m'];dx=float(a['dx_m'])
    ny,nx=bed.shape;x=(np.arange(nx)+.5)*dx;y=(np.arange(ny)+.5)*dx
    terrain=go.Surface(x=x,y=y,z=bed,surfacecolor=np.where(inside,bed,np.nan),colorscale=[[0,'#153c2c'],[.5,'#588858'],[1,'#c5b37b']],showscale=False,opacity=.97,name='Relieve del parque',hovertemplate='Este %{x:.0f} m<br>Norte %{y:.0f} m<br>Altura relativa %{z:.1f} m<extra></extra>')
    # Outside domain rendered separately, explicitly marked as extension.
    extension=go.Surface(x=x,y=y,z=np.where(inside,np.nan,bed),colorscale=[[0,'#26333e'],[1,'#53616c']],showscale=False,opacity=.45,name='Extensión de borde')
    bx=[];by=[];bz=[]
    elev=RegularGridInterpolator((y,x),bed,bounds_error=False,fill_value=None)
    for polygon in (geom.geoms if geom.geom_type=='MultiPolygon' else [geom]):
        coords=np.array(polygon.exterior.coords);xx=coords[:,0]-meta['origin_easting'];yy=coords[:,1]-meta['origin_northing']
        bx.extend([*xx,None]);by.extend([*yy,None]);bz.extend([*(elev(np.c_[yy,xx])+2),None])
    border=go.Scatter3d(x=bx,y=by,z=bz,mode='lines',line=dict(color='#f2bc65',width=4),name='Perímetro archivado',hoverinfo='skip')
    speedmax=max(float(np.linalg.norm(f['wind_velocity_m_s'],axis=0).max()) for f in arrays)
    def wind(f):
        xs,ys,zs,s=lines(f)
        return go.Scatter3d(x=xs,y=ys,z=zs,mode='lines',name='Flujo CFD',line=dict(color=s,colorscale='Turbo',cmin=0,cmax=max(speedmax,.01),width=4,colorbar=dict(title='m/s',x=.91,len=.55)),hoverinfo='skip')
    fig=go.Figure([terrain,extension,border,wind(arrays[0])])
    fig.frames=[go.Frame(name=str(i),data=[wind(f)],traces=[3]) for i,f in enumerate(arrays)]
    steps=[dict(label=f"{float(f['time_s']):.0f} s",method='animate',args=[[str(i)],dict(mode='immediate',frame=dict(duration=0,redraw=True),transition=dict(duration=0))]) for i,f in enumerate(arrays)]
    fig.update_layout(template='plotly_dark',paper_bgcolor='#101820',font=dict(color='#d9e5ee'),title=dict(text='DELTAX | CFD · PARQUE NATURAL METROPOLITANO',x=.035),margin=dict(l=0,r=0,t=80,b=0),scene=dict(xaxis_title='Este local (m)',yaxis_title='Norte local (m)',zaxis_title='Altura relativa (m)',aspectmode='data',camera=dict(eye=dict(x=1.5,y=-1.8,z=.95))),legend=dict(x=.02,y=.95),sliders=[dict(steps=steps,currentvalue=dict(prefix='Tiempo simulado: '),x=.15,len=.7,y=.02)],updatemenus=[dict(type='buttons',x=.02,y=.02,buttons=[dict(label='▶',method='animate',args=[None,dict(frame=dict(duration=800,redraw=True),fromcurrent=True)]),dict(label='Ⅱ',method='animate',args=[[None],dict(mode='immediate',frame=dict(duration=0,redraw=True))])])],annotations=[dict(text='DEM archivado + ERA5-Land · escenario inicializado con datos reales · no pronóstico · agua no inicializada',x=.035,y=1.03,xref='paper',yref='paper',showarrow=False,font=dict(size=12))])
    fig.write_html(out,include_plotlyjs=True,full_html=True,config={'scrollZoom':True,'displaylogo':False})
    if not any(v is not None for v in lines(arrays[-1])[0]):raise RuntimeError('No computed streamlines')
    print('VIEW_OK',out.stat().st_size,'terrain',bed.shape,'wind_max',speedmax,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dem',type=Path,required=True);p.add_argument('--met',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    cfg,meta,geom,inside=load(a.dem,a.met)
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/'source_provenance.json').write_text(json.dumps(meta,indent=2))
    print('TERRITORIAL_INPUT',json.dumps(meta),flush=True)
    result=execute(cfg,30.,a.out/'runs',a.out/'registry.sqlite',frames=5)
    if not result['diagnostics']['numerical_acceptance']:raise RuntimeError(result['diagnostics'])
    print('CFD_ACCEPTED',json.dumps(result['diagnostics']),flush=True)
    visualize(a.out/'runs'/result['run_id'],meta,geom,inside,a.out/'Panama-CFD.html')
