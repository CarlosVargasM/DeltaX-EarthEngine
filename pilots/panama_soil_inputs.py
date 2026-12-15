"""Read native SoilGrids cells and map six layers into the shared CFD soil column.
No new satellite requests. Native source values stay in SQL; no interpolation
between texture cells and no unsupported local values for missing pixels.
"""
import json
from pathlib import Path
import numpy as np
from pyproj import Transformer
import panama_cfd_view as base

SOIL_EDGES=np.array([0,.05,.15,.30,.60,1.,2.])
ERA5_EDGES=np.array([0,.07,.28,1.,2.89])
DEPTHS=('0-5cm','5-15cm','15-30cm','30-60cm','60-100cm','100-200cm')
SOURCES={'sand':('soil_sand','sand'), 'clay':('soil_clay','clay'),
         'silt':('soil_silt','silt'), 'density':('soil_density','bdod')}

def native_band(path,tid,band,xx,yy):
    with base.open_db(path) as c:
        rows=c.execute("""SELECT o.asset,o.col,o.row,o.value,g.crs,g.transform FROM observation o
            JOIN grid g ON g.id=o.grid JOIN progress p ON p.territory=o.territory
            AND p.source=o.source AND p.asset=o.asset AND p.band=o.band
            WHERE o.territory=? AND o.band=? AND o.valid=1 AND p.status='done'""",(tid,band)).fetchall()
    result=np.full(xx.shape,np.nan)
    groups={}
    for asset,col,row,value,crs,aff in rows:
        groups.setdefault((asset,crs,aff),{})[(col,row)]=value
    if len(groups)>1:raise ValueError('ambiguous native soil grid or acquisition: '+band)
    for (asset,crs,aff),values in groups.items():
        x,y=Transformer.from_crs(base.CRS,crs,always_xy=True).transform(xx,yy)
        a,b,c,d,e,f=json.loads(aff)
        inv=np.linalg.inv([[a,b],[d,e]])
        col,row=np.floor(np.einsum('ij,jkl->ikl',inv,np.stack((x-c,y-f)))).astype(int)
        result=np.array([values.get((i,j),np.nan) for i,j in zip(col.flat,row.flat)]).reshape(xx.shape)
    return result

def soil_inputs(root,tid,xx,yy,inside,landcover,weather):
    # Only identified non-water, non-built land-cover classes are modeled
    # here. Urban pavement and open water need different surface physics.
    active=inside & np.isin(landcover,[10,20,30,40,60,90,95,100])
    if not active.any():raise ValueError('no eligible soil cells')
    data={}
    for key,(source,band) in SOURCES.items():
        path=Path(root)/source/('panama-'+source+'.sqlite')
        data[key]=np.stack([native_band(path,tid,band+'_'+d+'_mean',xx,yy) for d in DEPTHS])
        if not np.isfinite(data[key][:,active]).all():raise ValueError('incomplete native soil data: '+key)
    # ISRIC original units: texture g/kg; bulk density cg/cm3.
    for key in ('sand','clay','silt'):data[key]/=1000.
    data['density']*=10.
    theta=np.array([weather['volumetric_soil_water_layer_'+str(i)] for i in range(1,5)])
    if not np.isfinite(theta).all() or np.any(theta<0) or np.any(theta>1):
        raise ValueError('invalid archived initial soil moisture')
    overlap=np.maximum(0.,np.minimum(SOIL_EDGES[1:,None],ERA5_EDGES[None,1:])-np.maximum(SOIL_EDGES[:-1,None],ERA5_EDGES[None,:-1]))
    dz=np.diff(SOIL_EDGES)
    initial=np.broadcast_to((overlap@theta/dz)[:,None,None],data['sand'].shape)
    cfg=dict(thickness_m=dz.tolist(),sand_fraction=np.where(active,data['sand'],0.).tolist(),
             clay_fraction=np.where(active,data['clay'],0.).tolist(),
             bulk_density_kg_m3=np.where(active,data['density'],0.).tolist(),
             initial_water_fraction=np.where(active,initial,0.).tolist(),active=active.tolist())
    from soil_column import SoilColumn
    SoilColumn(**cfg) # checks incompatible source water contents; no clipping
    return cfg,{'active_cells':int(active.sum()),'source_depth_edges_m':SOIL_EDGES.tolist(),
                'ERA5_initial_depth_edges_m':ERA5_EDGES.tolist(),
                'hydraulic_parameterization':'Cosby mineral-soil pedotransfer; predicted parameters, no local calibration',
                'mapping':'native SoilGrids cell assignment; no fabricated gap filling',
                'lower_boundary':'closed; no groundwater level or aquifer properties inferred'}
