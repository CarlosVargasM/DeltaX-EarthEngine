"""Three Panama sites, archived SQL only; shared CFD. No external data calls."""
import argparse, datetime, hashlib, json, sqlite3, shutil
from pathlib import Path
import numpy as np
from scipy.interpolate import griddata
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform
from shapely import contains_xy
import plotly.graph_objects as go
import panama_cfd_view as base
from runtime import execute

NAMES={'PA-PNM-01':'Parque Natural Metropolitano','PA-ANCON-01':'Cerro Ancón','PA-BIOMUSEO-01':'Biomuseo y Parque'}
BANDS=['u_component_of_wind_10m','v_component_of_wind_10m','temperature_2m','dewpoint_temperature_2m']
EXTRA=['skin_temperature','volumetric_soil_water_layer_1','volumetric_soil_water_layer_2','volumetric_soil_water_layer_3','volumetric_soil_water_layer_4','total_precipitation_hourly','surface_runoff_hourly','surface_pressure','leaf_area_index_high_vegetation','leaf_area_index_low_vegetation']

def read(c,tid,band,asset=None):
    old=base.TID
    try:
        base.TID=tid
        return base.records(c,band,asset)
    finally:
        base.TID=old

def weather(c,tid):
    q="""SELECT o.asset,MAX(CAST(a.stamp AS INTEGER)) FROM observation o
      JOIN progress p ON p.territory=o.territory AND p.source=o.source AND p.asset=o.asset AND p.band=o.band
      JOIN acquisition a ON a.source=o.source AND a.asset=o.asset
      WHERE o.territory=? AND o.valid=1 AND p.status='done' AND o.band IN (?,?,?,?)
      GROUP BY o.asset HAVING COUNT(DISTINCT o.band)=4 ORDER BY 2 DESC"""
    for site in dict.fromkeys([tid,'PA-ANCON-01','PA-PNM-01']):
        result=c.execute(q,[site,*BANDS]).fetchall()
        if not result:continue
        series=[]
        for asset,stamp in result:
            vals={}
            for b in BANDS+EXTRA:
                r=read(c,site,b,asset)
                if r: vals[b]=float(np.mean([z[3] for z in r]))
            series.append({'asset':asset,'stamp_ms':stamp,**vals})
        # Select latest hour with measured positive hourly rain when available; otherwise latest.
        wet=[r for r in series if r.get('total_precipitation_hourly',0)>0]
        return site, (wet or series)[0],series
    raise ValueError('No valid archived meteorological reference')

def layer(path,tid,band,xx,yy,inside):
    with base.open_db(path) as c:
        rows=read(c,tid,band)
    if not rows:
        return np.full(xx.shape,np.nan),{'band':band,'valid_samples':0,'status':'missing'}
    p=base.points(rows)
    a=griddata(p[:,:2],p[:,2],(xx,yy),method='nearest')
    a[~inside]=np.nan
    return a,{'band':band,'valid_samples':len(p),'assets':sorted(set(r[0] for r in rows)),'mapping':'nearest native observation inside archived perimeter'}

def archived_forcing(series,seconds):
    # Instantaneous ERA5 references are timestamped at the hour; hourly
    # precipitation increments end at that hour. Align both on the same clock.
    # No extension beyond the available timestamps or across missing hours.
    series=sorted(series,key=lambda row:row['stamp_ms'])
    w=series[0]; start_ms=w['stamp_ms']
    near_surface=[];forcing=[]
    for i,row in enumerate(series):
        time_s=(row['stamp_ms']-start_ms)/1000
        if i and time_s!=near_surface[-1]['time_s']+3600:
            raise ValueError('missing hourly atmospheric reference')
        u,v,t,td=[row[b] for b in BANDS]
        pressure=row.get('surface_pressure');skin=row.get('skin_temperature')
        if pressure is None or skin is None or not np.isfinite([u,v,t,td,pressure,skin]).all() or not (180<t<350 and 180<td<350 and 50000<pressure<110000 and 180<skin<350):
            raise ValueError('missing or invalid archived atmospheric reference')
        e=611.2*np.exp(17.67*(td-273.15)/(td-29.65)); vapor=float(.622*e/(pressure-e))
        near_surface.append(dict(time_s=time_s,u10=u,v10=v,t2=t,vapor2=vapor,pressure=pressure,skin_temperature=skin,source_asset=row['asset']))
        if i:
            rain=row.get('total_precipitation_hourly')
            if rain is None or not np.isfinite(rain) or rain<0:
                raise ValueError('missing or invalid archived hourly rainfall; no invented gap filling')
            forcing.append(dict(start_s=time_s-3600,end_s=time_s,precipitation_kg_m2_s=rain*1000/3600,source_asset=row['asset']))
        if time_s>=seconds:break
    if not forcing or forcing[-1]['end_s']<seconds:raise ValueError('archived weather does not cover requested duration')
    return w,start_ms,near_surface,forcing

def prepare(root,tid,dz,top,seconds):
    dem=root/'dem/panama-dem_copernicus.sqlite'
    met=root/'weather/panama-era5_land.sqlite'
    with base.open_db(dem) as c:
        g=shape(json.loads(c.execute('SELECT geometry FROM territory WHERE id=?',(tid,)).fetchone()[0]))
        rows=read(c,tid,'DEM');p=base.points(rows)
    geom=transform(Transformer.from_crs('EPSG:4326',base.CRS,always_xy=True).transform,g)
    x0,y0,x1,y1=geom.bounds
    dx=10.
    dz=float(dz)
    if not np.isfinite(dz) or dz<=0:raise ValueError('invalid vertical spacing')
    # At least three cells per horizontal dimension; local rectangular domain.
    nx=max(3,int(np.ceil((x1-x0)/dx)));ny=max(3,int(np.ceil((y1-y0)/dx)))
    x=x0+(np.arange(nx)+.5)*dx;y=y0+(np.arange(ny)+.5)*dx;xx,yy=np.meshgrid(x,y)
    inside=contains_xy(geom,xx,yy)
    if not inside.any():raise ValueError('empty mesh interior')
    try: lin=griddata(p[:,:2],p[:,2],(xx,yy),method='linear')
    except Exception:lin=np.full(xx.shape,np.nan)
    bed=np.where(np.isfinite(lin),lin,griddata(p[:,:2],p[:,2],(xx,yy),method='nearest'))
    offset=float(bed.min());bed-=offset
    # Shared domain ceiling, supplied by the physical-domain configuration.
    if not np.isfinite(top) or top<=float(bed.max())+dz/2:raise ValueError('atmospheric domain must extend above terrain')
    nz=int(round(top/dz))
    if not np.isclose(nz*dz,top):raise ValueError('vertical levels must share common ceiling')
    with base.open_db(met) as c: reference,w,series=weather(c,tid)
    w,start_ms,near_surface,forcing=archived_forcing(series,seconds)
    initial=near_surface[0]
    u,v,t,vapor=(initial[k] for k in ('u10','v10','t2','vapor2'))
    layers={};sources={}
    for key,source,band in [('landcover','worldcover','Map'),('hydro_water','hydro','wat'),('upstream_km2','hydro','upa'),('drainage_height','hydro','hnd'),('surface_water','surface_water','max_extent'),('water_occurrence','surface_water','occurrence'),('treecover2000','forest','treecover2000')]:
        layers[key],sources[key]=layer(root/source/('panama-'+source+'.sqlite'),tid,band,xx,yy,inside)
    # WorldCover tree class 10 and mangrove 95; coarse LAI from archived ERA5, assumed canopy height.
    # LAD parameterization only, not measured tree heights. No extrapolation outside polygon.
    forest=np.isin(layers['landcover'],[10,95])&inside
    shrubs=np.isin(layers['landcover'],[20,30,40])&inside
    high=w.get('leaf_area_index_high_vegetation')
    low=w.get('leaf_area_index_low_vegetation')
    lad=np.zeros((nz,ny,nx))
    z=(np.arange(nz)[:,None,None]+.5)*dz-bed
    # Integrate over the layer intersecting the canopy to avoid vanishing thin canopy at coarse dz.
    for mask,lai,height in [(forest,high,15.),(shrubs,low,2.)]:
        if lai is not None and 0<=lai<=15:
            thickness=np.maximum(0,np.minimum(z+dz/2,height)-np.maximum(z-dz/2,0))
            lad+=mask[None,:,:]*lai/height*thickness/dz*(z>=0)
    # The first interval supplies surface flux; it does not measure a vertical profile.
    # Invert the Kessler bulk flux relation rho*q*terminal_velocity(q).
    # This initial column is modeled from the surface flux, NOT a measured profile.
    rho=1.225; exponent=.1364
    coefficient=36.34*(.001*rho)**exponent*(rho/1.16)**(-.5)
    flux=forcing[0]['precipitation_kg_m2_s']
    r=(flux/(rho*coefficient))**(1/(1+exponent))
    rain_field=np.where(inside[None,:,:],np.full((nz,ny,nx),r),0.)
    skin=w.get('skin_temperature')
    cfg=dict(scenario_id=tid,kind='territorial_input',bed=bed.tolist(),depth=np.zeros_like(bed).tolist(),dx=dx,dz=dz,nz=nz,periodic=[True,True],wind=[u,v],temperature=t,vapor=vapor,rain=rain_field.tolist(),rain_fall_speed=None,vegetation_lad=lad.tolist())
    cfg['surface_weather_forcing']=forcing
    cfg['near_surface_weather']=near_surface
    cfg['surface_precipitation_mask']=inside.tolist()
    if skin is not None and 180<=skin<=350:cfg['surface_temperature']=skin
    meta=dict(terrain_native_resolution='Copernicus GLO-30; interpolated computational bed, native DEM preserved separately',domain_top_m=top,territory=tid,name=NAMES[tid],weather_reference=reference,weather_is_local=reference==tid,selected_hour=w,available_hours=series,terrain_samples=len(p),dem_assets=sorted(set(row[0] for row in rows)),crs=base.CRS,origin_easting=x0,origin_northing=y0,elevation_offset_m=offset,dx_m=dx,dz_m=dz,grid_shape=[nz,ny,nx],extrapolated_terrain_cells=int((~np.isfinite(lin)).sum()),source_layers=sources,source_sha256={str(path.relative_to(root)):hashlib.sha256(path.read_bytes()).hexdigest() for path in root.rglob('*.sqlite')},model_assumptions={'boundary':'periodic; terrain outside polygon extended from nearest DEM','vegetation':'ERA5 LAI with assumed canopy heights 15 m trees / 2 m low vegetation, mapped by historical WorldCover','rain':'hourly mean precipitation converted to initial rain mixing ratio with assumed fall speed 5 m/s; not continuous forcing','water':'zero initial depth; runoff produced by model precipitation only; historic mapped water is not measured depth','soil':'volumetric moisture and hydrology are contextual layers, not infiltration or groundwater solver','weather':'ERA5 coarse uniform; nearby land cell used if no valid local weather; not forecast'})
    # Local initial moisture is mandatory for the soil solver. Never borrow
    # a neighboring park's moisture or substitute a guessed depth.
    from panama_soil_inputs import soil_inputs
    if reference==tid:
        try:
            cfg['soil_column'],meta['soil_column']=soil_inputs(root,tid,xx,yy,inside,layers['landcover'],w)
        except (ValueError,KeyError,FileNotFoundError) as exc:
            meta['soil_column']={'status':'unavailable','reason':str(exc)}
    else:
        meta['soil_column']={'status':'unavailable','reason':'no local initial ERA5 soil moisture'}
    meta['model_assumptions']['soil']='Optional conservative soil-column infiltration where native soil data and local ERA5 moisture are consistent; groundwater not modeled; unavailable conditions reported explicitly'
    meta['surface_weather_forcing']=forcing
    meta['near_surface_weather']=near_surface
    meta['model_assumptions']['weather']='Time-varying ERA5-Land reference increments at nearest resolved 10 m wind and 2 m thermodynamic levels; prescribed reference pressure and skin temperature; nearby land cell explicitly labeled if local coverage absent; not upper-air assimilation'
    meta['forcing_start_ms']=start_ms
    meta['model_assumptions']['rain']='Archived hourly ERA5-Land ground precipitation is prescribed within the park; model atmospheric deposition retained separately; initial atmospheric profile remains parameterized; Kessler state-dependent terminal velocity, not observed drop speeds'
    return cfg,meta,geom,inside,layers

def figure(run,meta,geom,inside,layers,out):
    files=sorted(run.glob('frame_*.npz'));frames=[np.load(p) for p in files]
    a=frames[0];bed=a['bed_m'];dx=float(a['dx_m']);dz=float(a['dz_m']);ny,nx=bed.shape;nz=a['air_mask'].shape[0]
    x=(np.arange(nx)+.5)*dx;y=(np.arange(ny)+.5)*dx
    X,Y=np.meshgrid(x,y);Z=(np.arange(nz)+.5)*dz
    def surf(name,z,val,scale,visible=True,opacity=1.,unit='',cmin=None,cmax=None):
        return go.Surface(x=x,y=y,z=z,surfacecolor=val,colorscale=scale,name=name,showlegend=True,showscale=False,visible=visible,opacity=opacity,cmin=cmin,cmax=cmax,hovertemplate=name+' %{surfacecolor:.3g} '+unit+'<extra></extra>')
    land=np.where(inside,bed,np.nan)
    terrain=surf('Relieve DEM',land,land,'Earth',unit='m')
    outside=surf('Extensión DEM estimada',np.where(inside,np.nan,bed),bed,'Greys',opacity=.35)
    from scipy.interpolate import RegularGridInterpolator
    interp=RegularGridInterpolator((y,x),bed,bounds_error=False,fill_value=None)
    bx=[];by=[];bz=[]
    for polygon in (geom.geoms if geom.geom_type=='MultiPolygon' else [geom]):
        for ring in [polygon.exterior,*polygon.interiors]:
            c=np.array(ring.coords);xx=c[:,0]-meta['origin_easting'];yy=c[:,1]-meta['origin_northing']
            bx.extend([*xx,None]);by.extend([*yy,None]);bz.extend([*(interp(np.c_[yy,xx])+1),None])
    border=go.Scatter3d(x=bx,y=by,z=bz,mode='lines',line=dict(color='#f5c86d',width=4),name='Perímetro',hoverinfo='skip')
    vmax=max(float(np.linalg.norm(f['wind_velocity_m_s'],axis=0).max()) for f in frames)
    maxrain=max(float(f['precipitation_mm_h'].max()) for f in frames)
    maxdepth=max(float(f['water_depth_m'].max()) for f in frames)
    def dyn(f):
        xs,ys,zs,s=base.lines(f)
        wind=go.Scatter3d(x=xs,y=ys,z=zs,mode='lines',name='Viento CFD (m/s)',line=dict(color=s,colorscale='Turbo',cmin=0,cmax=max(vmax,.01),width=4,colorbar=dict(title='m/s',x=.92,len=.5)),hoverinfo='skip')
        h=f['water_depth_m'];wet=(h>1e-8)&inside
        # Depth shown on true elevation; no fake depth amplification.
        water=surf('Agua simulada (m)',np.where(wet,bed+h,np.nan),np.where(wet,h,np.nan),'Blues',opacity=.9,unit='m',cmin=0,cmax=max(maxdepth,1e-8))
        rain=f['precipitation_mm_h'];pr=surf('Precipitación CFD (mm/h)',np.where((rain>0)&inside,bed+.3,np.nan),np.where(inside,rain,np.nan),'Blues','legendonly',.85,'mm/h',0,max(maxrain,1e-8))
        k=np.argmax(f['air_mask'],axis=0);ind=(k,*np.indices(bed.shape))
        temp=f['temperature_K'][ind]-273.15;thermal=surf('Temperatura CFD (°C)',land+.7,np.where(inside,temp,np.nan),'Inferno','legendonly',.95,'°C')
        return [wind,water,pr,thermal]
    static=[terrain,outside,border]
    for key,name,scale,unit in [('landcover','Cobertura WorldCover','Viridis','clase'),('hydro_water','Agua MERIT','Blues','máscara'),('upstream_km2','Área aguas arriba MERIT','Cividis','km²'),('drainage_height','Altura sobre drenaje MERIT','Viridis','m'),('surface_water','Extensión histórica JRC','Blues','máscara'),('water_occurrence','Ocurrencia agua JRC','Blues','%'),('treecover2000','Cobertura arbórea 2000','Greens','%')]:
        val=layers[key]
        if np.isfinite(val).any():static.append(surf(name,land+.5,val,scale,'legendonly',.95,unit))
    soil=meta['selected_hour'].get('volumetric_soil_water_layer_1')
    if soil is not None:static.append(surf('Humedad suelo ERA5',land+.5,np.where(inside,soil,np.nan),'Teal','legendonly',.95,'m³/m³'))
    offset=len(static); dynamic=[dyn(f) for f in frames]
    fig=go.Figure(static+dynamic[0])
    fig.frames=[go.Frame(name=str(i),data=d,traces=list(range(offset,offset+4))) for i,d in enumerate(dynamic)]
    steps=[dict(label=f"{float(f['time_s']):.0f} s",method='animate',args=[[str(i)],dict(mode='immediate',frame=dict(duration=0,redraw=True),transition=dict(duration=0))]) for i,f in enumerate(frames)]
    w=meta['selected_hour'];stamp=datetime.datetime.fromtimestamp(w['stamp_ms']/1000,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    rain=w.get('total_precipitation_hourly');raintext='sin dato' if rain is None else f'{1000*rain:.2f} mm/h'
    weatherlabel='celda local' if meta['weather_is_local'] else 'referencia cercana '+meta['weather_reference']
    fig.update_layout(template='plotly_dark',paper_bgcolor='#0e161e',title=dict(text='DELTAX | '+meta['name'].upper()+'<br><sup>'+stamp+' · '+weatherlabel+' · lluvia ERA5 '+raintext+' · escenario, no pronóstico</sup>',x=.025),margin=dict(l=0,r=0,t=85,b=10),scene=dict(xaxis_title='Este local (m)',yaxis_title='Norte local (m)',zaxis_title='Altura relativa (m)',aspectmode='data',camera=dict(eye=dict(x=1.6,y=-1.65,z=1.05))),legend=dict(x=.01,y=.98,font=dict(size=11)),sliders=[dict(steps=steps,currentvalue=dict(prefix='Tiempo simulado: '),x=.18,len=.68,y=.02)],updatemenus=[dict(type='buttons',x=.02,y=.02,buttons=[dict(label='▶',method='animate',args=[None,dict(frame=dict(duration=750,redraw=True),fromcurrent=True)]),dict(label='Ⅱ',method='animate',args=[[None],dict(mode='immediate',frame=dict(duration=0,redraw=True))])])])
    fig.write_html(out,include_plotlyjs=True,config={'scrollZoom':True,'displaylogo':False})
    print('VIEW_OK',out.stat().st_size,'max_water_m',maxdepth,'max_precip_mm_h',maxrain,'max_wind_m_s',vmax,flush=True)

def final_metrics(frame,inside):
    """Compare final-time physical fields on identical 10 m horizontal cells.
    Sample wind at common physical elevations above ground, not layer indices.
    Rain mixing ratio is integrated vertically; water is depth averaged by solver.
    """
    with np.load(frame) as f:
        bed=f['bed_m'];dz=float(f['dz_m']);mask=f['air_mask']
        w=f['wind_velocity_m_s'];nz=mask.shape[0]
        first=np.argmax(mask,axis=0)
        yy,xx=np.indices(bed.shape)
        out={}
        for agl in (10.,30.,60.):
            k=(bed+agl)/dz-.5
            lo=np.clip(np.maximum(np.floor(k).astype(int),first),0,nz-1)
            hi=np.minimum(lo+1,nz-1)
            a=np.clip(k-lo,0,1)
            out[f'wind_{int(agl)}m']=((1-a)[None]*w[:,lo,yy,xx]+a[None]*w[:,hi,yy,xx])[:,inside]
        out['water_depth']=f['water_depth_m'][inside]
        out['water_velocity']=f['water_velocity_m_s'][:,inside]
        out['precipitation']=f['precipitation_mm_h'][inside]
        out['rain_column']=np.sum(np.where(mask,f['rain_kg_kg'],0.),axis=0)[inside]*dz
    return out

def comparison(a,b):
    # Proposed engineering screening tolerance, not field validation.
    # Absolute floors prevent division by numerically negligible fields.
    floors={'wind_10m':.01,'wind_30m':.01,'wind_60m':.01,
            'water_depth':1e-6,'water_velocity':1e-6,'precipitation':.001,'rain_column':1e-6}
    report={}
    for k in a:
        diff=float(np.sqrt(np.mean((a[k]-b[k])**2)))
        ref=float(np.sqrt(np.mean(b[k]**2)))
        report[k]={'rms_difference':diff,'rms_reference':ref,'relative':diff/max(ref,floors[k])}
    return report

def run_refinement(root,tid,out,seconds,frames,vertical_spacings,domain_top,trajectory_seeds):
    if len(vertical_spacings)<2 or not all(np.isfinite(d) and d>0 for d in vertical_spacings) or not all(a>b for a,b in zip(vertical_spacings,vertical_spacings[1:])):raise ValueError('supply at least two strictly refining vertical spacings')
    if type(frames) is not int or frames<2:raise ValueError('at least two output frames required')
    if not np.isfinite(seconds) or seconds<=0:raise ValueError('duration must be finite and positive')
    out.mkdir(parents=True,exist_ok=True)
    trials=[];previous=None
    for dz in vertical_spacings:
        cfg,meta,geom,inside,layers=prepare(root,tid,dz,domain_top,seconds)
        cfg['trajectory_seed_count']=trajectory_seeds
        meta['trajectory_seed_count']=trajectory_seeds
        dest=out/'vertical_trials'/('dz_'+str(dz))
        dest.mkdir(parents=True,exist_ok=False)
        (dest/'source_provenance.json').write_text(json.dumps(meta,indent=2,allow_nan=False))
        np.savez_compressed(dest/'archived_layers.npz',inside=inside,**layers)
        print('TERRITORY_INPUT',tid,'dx',cfg['dx'],'dz',dz,'shape',meta['grid_shape'],flush=True)
        result=execute(cfg,seconds,dest/'runs',dest/'registry.sqlite',frames=frames)
        print('CFD_DIAGNOSTICS',json.dumps(result['diagnostics']),flush=True)
        if not result['diagnostics']['numerical_acceptance']:raise RuntimeError('numerical rejection at dz='+str(dz))
        last=sorted((dest/'runs'/result['run_id']).glob('frame_*.npz'))[-1]
        current=final_metrics(last,inside)
        trial={'dz_m':dz,'grid_shape':meta['grid_shape'],'run_id':result['run_id'],'numerical':result['diagnostics']}
        if previous is not None:trial['comparison_with_previous']=comparison(previous,current)
        trials.append(trial);previous=current
        (out/'vertical_convergence.json').write_text(json.dumps({'horizontal_m':10,'trials':trials,'status':'in_progress'},indent=2,allow_nan=False))
    report={'horizontal_m':10,'trials':trials,'simulated_seconds':seconds,'output_frames':frames,
            'status':'comparisons_reported_no_acceptance_threshold',
            'selected_dz_m':None,'visualized_dz_m':trials[-1]['dz_m'],
            'limitations':'Time-varying archived surface precipitation and near-surface meteorological references; initial upper-air and vertical rain profiles remain parameterized; finest trial displayed for comparison, not selected as validated resolution'}
    (out/'vertical_convergence.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('VERTICAL_CONVERGENCE',json.dumps(report),flush=True)
    for name in ('runs','registry.sqlite','source_provenance.json','archived_layers.npz'):
        shutil.move(str(dest/name),str(out/name))
    # Use the existing continuous viewer with the full native terrain, not a static image.
    from panama_native_view import build_view
    build_view(out,root,out/(tid+'-CFD.html'))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--territory',choices=NAMES,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--seconds',type=float,required=True);p.add_argument('--frames',type=int,required=True);p.add_argument('--vertical-spacings',type=float,nargs='+',required=True);p.add_argument('--domain-top',type=float,required=True);p.add_argument('--trajectory-seeds',required=True,help='positive count or all eligible cells');a=p.parse_args()
    run_refinement(a.root,a.territory,a.out,a.seconds,a.frames,a.vertical_spacings,a.domain_top,None if a.trajectory_seeds=='all' else int(a.trajectory_seeds))
