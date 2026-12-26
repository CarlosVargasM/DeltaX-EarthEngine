"""Native RF sidecar. Original GEE monthly result is never overwritten."""
if __package__:
    from .gee_quota import daily_quota_rejected
else:
    from gee_quota import daily_quota_rejected

import json, csv, math
from pathlib import Path
from datetime import date,timedelta
import numpy as np
from rasterio.io import MemoryFile
from rasterio.warp import transform_geom
from shapely.geometry import shape,Polygon
import ee
NAMES=['NDVI','EVI','SAVI','NDRE','NDMI','NBR']
CLASSES={10:'tree_cover',20:'shrubland',30:'grassland',40:'cropland',50:'built_up',60:'bare_sparse',90:'wetland_vegetation'}
def features(im):
    scl=im.select('SCL');b=im.select(['B2','B4','B5','B8','B11','B12']).multiply(.0001)
    n,r,blue,re,sw1,sw2=[b.select(k) for k in ['B8','B4','B2','B5','B11','B12']]
    def ratio(a,d,name):return a.divide(d).updateMask(d.gt(0)).rename(name)
    vals=[ratio(n.subtract(r),n.add(r),'NDVI'),ratio(n.subtract(r).multiply(2.5),n.add(r.multiply(6)).subtract(blue.multiply(7.5)).add(1),'EVI'),ratio(n.subtract(r).multiply(1.5),n.add(r).add(.5),'SAVI'),ratio(n.subtract(re),n.add(re),'NDRE'),ratio(n.subtract(sw1),n.add(sw1),'NDMI'),ratio(n.subtract(sw2),n.add(sw2),'NBR')]
    result=ee.Image.cat(vals)
    valid=scl.eq(4).Or(scl.eq(5)).And(b.reduce(ee.Reducer.min()).gte(0)).And(result.reduce(ee.Reducer.min()).gte(0))
    return result.updateMask(valid)
def run(region,polygon,monthly,grid_fn,out='rf-parallel'):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    result={'status':'not_calculated','note':'Experimental sidecar; common 20 m grid, native RF, original GEE 10 m totals unchanged. Historical WorldCover labels are proxies. No separate road or species measurement.','months':[]}
    def save():
        (out/'parallel-results.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    try:
        selected=[m for m in monthly['months'] if m['status']=='calculated']
        if not selected:raise ValueError('No original accepted scenes')
        # The spatial blocks follow the UTM zone of the territory, wherever it is.
        crs=grid_fn(polygon,20)['crsCode'] if grid_fn else 'EPSG:4326'
        # Independent reference acquisition: every scene of one historical time window, no MRV data.
        ref=region.buffer(10000,10).difference(region.buffer(2000,10),10)
        d=date.fromisoformat(selected[0]['date'])
        coll=ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterBounds(ref).filterDate((d-timedelta(days=15)).isoformat(),(d+timedelta(days=16)).isoformat())
        comp=coll.map(features).median()
        wc=ee.Image('ESA/WorldCover/v200/2021').select('Map')
        allowed=wc.remap(list(CLASSES),list(CLASSES),0)
        label=allowed.rename('label').toInt().updateMask(allowed.neq(0))
        xy=ee.Image.pixelCoordinates(ee.Projection(crs).atScale(1000))
        group=xy.select('x').multiply(73856093).add(xy.select('y').multiply(19349663)).abs().mod(10).rename('group').toInt()
        sample=comp.addBands(label).addBands(group).stratifiedSample(numPoints=150,classBand='label',region=ref,scale=20,seed=42,tileScale=4)
        train=sample.filter(ee.Filter.lt('group',7));val=sample.filter(ee.Filter.eq('group',7));test=sample.filter(ee.Filter.gte('group',8))
        counts={k:s.aggregate_histogram('label').getInfo() for k,s in [('train',train),('validation',val),('test',test)]}
        supported=sorted(int(k) for k,n in counts['train'].items() if n>=5)
        if len(supported)<2:raise ValueError('Insufficient training classes')
        # Native classifiers use contiguous class IDs; retain original semantic codes in reports.
        def reencode(feature):
            return feature.set('class_id',ee.List(supported).indexOf(feature.get('label')))
        train=train.filter(ee.Filter.inList('label',supported)).map(reencode)
        rf=ee.Classifier.smileRandomForest(numberOfTrees=100,seed=42).train(features=train,classProperty='class_id',inputProperties=NAMES)
        def assess(samples):
            s=samples.filter(ee.Filter.inList('label',supported)).map(reencode);cm=s.classify(rf).errorMatrix('class_id','classification',list(range(len(supported))))
            return {'order':supported,'matrix':cm.array().getInfo(),'accuracy':cm.accuracy().getInfo()}
        result.update(status='experimental',training={'reference':'ESA WorldCover 2021','scene_ids':coll.aggregate_array('system:index').getInfo(),'counts':counts,'supported_classes':supported,'unsupported_classes':[k for k in CLASSES if k not in supported],'validation':assess(val),'test':assess(test)})
        grid=grid_fn(polygon,20);geom=shape(transform_geom('EPSG:4326',grid['crsCode'],polygon));previous=None
        for m in monthly['months']:
            row={'month':m['month'],'original':m,'status':'no_data'}
            if m['status']!='calculated':
                previous=None;result['months'].append(row);continue
            try:
                im=ee.Image('COPERNICUS/S2_SR_HARMONIZED/'+m['scene_id'])
                f=features(im);cls=f.classify(rf).remap(list(range(len(supported))),supported).rename('class')
                raster=f.addBands(cls).toFloat().unmask(-9999,sameFootprint=False)
                blob=ee.data.computePixels({'expression':raster,'fileFormat':'GEO_TIFF','grid':grid})
                with MemoryFile(blob) as mem,mem.open() as ds:
                    vals=ds.read().astype(float);tr=ds.transform
                h,w=vals.shape[1:];weights=np.zeros((h,w))
                for y in range(h):
                    for x in range(w):
                        p=Polygon([tr*(x,y),tr*(x+1,y),tr*(x+1,y+1),tr*(x,y+1)])
                        weights[y,x]=p.intersection(geom).area/10000
                valid=(weights>0)&np.all(np.isfinite(vals)&(vals!=-9999),axis=0)
                codes=vals[-1];density=(vals[0]-.2)*80
                def stats(mask):
                    area=float(weights[mask].sum());indices={}
                    for i,n in enumerate(NAMES):
                        a=vals[i][mask];ww=weights[mask]
                        indices[n]={'mean':float(np.average(a,weights=ww)) if area else None,'min':float(a.min()) if area else None,'max':float(a.max()) if area else None}
                    ok=mask&(density>=0);ba=float(weights[ok].sum());b=float((density[ok]*weights[ok]).sum()) if ba else None
                    return {'area_ha':area,'indices':indices,'biomass_valid_ha':ba,'agbd_t_ha':b/ba if ba else None,'biomass_t':b,'carbon_t':b*.47 if b is not None else None,'co2_t':b*.47*44/12 if b is not None else None}
                classes={CLASSES[k]:stats(valid&(codes==k)) for k in supported}
                classes['no_data']={'area_ha':float(weights[~valid].sum())}
                assert math.isclose(sum(v['area_ha'] for v in classes.values()),weights.sum(),abs_tol=.0001)
                row.update(status='experimental',date=m['date'],scene_id=m['scene_id'],baseline_common_support=stats(valid),random_forest_classes=classes,random_forest_binary={'cultivated':stats(valid&(codes==40)) if 40 in supported else None,'noncultivated':stats(valid&(codes!=40)) if 40 in supported else None,'no_data':classes['no_data']})
                if previous is not None:
                    old,oldcode,oldvalid=previous
                    common=valid&oldvalid&(density>=0)&(old>=0)
                    def delta(mask):
                        a=float(weights[mask].sum())
                        if not a:return None
                        b=float((old[mask]*weights[mask]).sum());c=float((density[mask]*weights[mask]).sum())
                        return {'common_ha':a,'delta_biomass_t':c-b,'delta_co2_t':(c-b)*.47*44/12,'delta_biomass_pct':100*(c-b)/b if b else None}
                    row['temporal_change']={'all_common':delta(common),**{CLASSES[k]:delta(common&(codes==k)&(oldcode==k)) for k in supported},'changed_class':delta(common&(codes!=oldcode))}
                previous=(density,codes,valid)
            except Exception as exc:
                row.update(status='error',reason=str(exc));previous=None
                if daily_quota_rejected(exc):
                    result['months'].append(row);save()
                    raise
            result['months'].append(row);save()
    except Exception as exc:
        result.update(status='error',reason=str(exc))
        if daily_quota_rejected(exc):
            result['quota_exhausted']=True
    save()
    with (out/'parallel-results.csv').open('w') as f:
        fields=['month','status','method','class','area_ha','biomass_valid_ha','agbd_t_ha','biomass_t','carbon_t','co2_t']+[n+'_'+s for n in NAMES for s in ('mean','min','max')]
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for m in result['months']:
            for method,classes in [('baseline_common',{'all':m['baseline_common_support']} if 'baseline_common_support' in m else {}),('random_forest',m.get('random_forest_classes',{}))]:
                for label,d in classes.items():
                    row={k:d.get(k) for k in fields};row.update(month=m['month'],status=m['status'],method=method,**{'class':label})
                    for n,ss in d.get('indices',{}).items():
                        for s in ('mean','min','max'):row[n+'_'+s]=ss[s]
                    w.writerow(row)
    print('RF_PARALLEL_STATUS',result['status'],flush=True)
    return result

