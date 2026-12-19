"""Recreate every alpha-valid complete PNM crown crop from the four original TIFFs."""
import argparse, hashlib, json, math, zipfile
from pathlib import Path
import numpy as np
import rasterio
from rasterio.windows import Window
from pyproj import Transformer
from PIL import Image
from io import BytesIO

def sha(p):
    with open(p,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def prepare(source,coverage,crowns,output):
    report=json.loads(coverage.read_text())
    assert sha(crowns)==report['candidate_geojson_sha256']
    features={f['properties']['id']:f for f in json.loads(crowns.read_text())['features']}
    complete=[c for c in report['covered_candidates'] if c['complete_square_in_single_tile']]
    assert len(complete)==report['candidate_complete_square_in_single_tile_unique']
    paths={t['name']:t for t in report['tiles']}
    rows=[]
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_STORED) as z:
        for tile,meta in paths.items():
            p=source/tile
            assert sha(p)==meta['sha256']
            with rasterio.open(p) as ds:
                t=Transformer.from_crs('EPSG:4326',ds.crs,always_xy=True)
                for rec in complete:
                    if rec['tile']!=tile:continue
                    f=features[rec['id']]
                    lon,lat=f['geometry']['coordinates']
                    x,y=t.transform(lon,lat)
                    col,row=~ds.transform*(x,y)
                    radius=f['properties']['equivalent_crown_diameter_m']/2
                    pc=abs(ds.transform.a);pr=abs(ds.transform.e)
                    left=math.floor(col-radius/pc);right=math.ceil(col+radius/pc)
                    top=math.floor(row-radius/pr);bottom=math.ceil(row+radius/pr)
                    assert 0<=left<right<=ds.width and 0<=top<bottom<=ds.height
                    w=Window(left,top,right-left,bottom-top)
                    rgb=ds.read((1,2,3),window=w)
                    valid=(ds.dataset_mask(window=w)>0)&np.any(rgb!=0,axis=0)
                    assert valid.all()
                    with BytesIO() as b:
                        Image.fromarray(np.moveaxis(rgb,0,-1),'RGB').save(b,format='PNG')
                        data=b.getvalue()
                    fn='crops/'+rec['id'].replace(':','_')+'.png'
                    z.writestr(fn,data)
                    rows.append({'candidate_id':rec['id'],'path':fn,'sha256':hashlib.sha256(data).hexdigest(),'source_tile':tile,'source_tile_sha256':meta['sha256'],'crs':ds.crs.to_string(),'transform':list(ds.window_transform(w))[:6],'window_col_row_width_height':[left,top,right-left,bottom-top],'center_pixel_xy':[col-left,row-top],'center_wgs84':[lon,lat],'equivalent_diameter_m':radius*2,'height_m':f['properties']['height_m'],'width_px':right-left,'height_px':bottom-top,'valid_pixels':int(valid.sum()),'species':None})
        assert len(rows)==len(complete) and len({r['candidate_id'] for r in rows})==len(rows)
        manifest={'schema':'deltax-pnm-vision-input-v1','source_doi':report['source_doi'],'source_year':2023,'crown_inventory_sha256':report['candidate_geojson_sha256'],'eligible_crops':len(rows),'geometry_note':'Square at equivalent CHMv2 diameter; not confirmed individual crown boundary. Native RGB pixels, no resizing or enhancement. Source image alpha and nonblack validity verified for every pixel.','species_inference_executed':False,'crops':rows}
        z.writestr('manifest.json',json.dumps(manifest,indent=2))
    with zipfile.ZipFile(output) as z:
        assert z.testzip() is None
        m=json.loads(z.read('manifest.json'))
        for r in m['crops']:
            data=z.read(r['path']);assert hashlib.sha256(data).hexdigest()==r['sha256']
            with Image.open(BytesIO(data)) as im:assert im.size==(r['width_px'],r['height_px']) and im.mode=='RGB'
    print(json.dumps({'crops':len(rows),'total_native_rgb_pixels':sum(r['valid_pixels'] for r in rows),'min_side_px':min(min(r['width_px'],r['height_px']) for r in rows),'max_side_px':max(max(r['width_px'],r['height_px']) for r in rows),'bytes':output.stat().st_size,'sha256':sha(output)},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('source','coverage','crowns','output'):p.add_argument(name,type=Path)
    a=p.parse_args();prepare(a.source,a.coverage,a.crowns,a.output)
