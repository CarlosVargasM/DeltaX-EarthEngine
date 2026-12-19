from pathlib import Path
import argparse
import hashlib,json,math
import numpy as np
import rasterio
from pyproj import Transformer
parser=argparse.ArgumentParser()
parser.add_argument('--root',default='pnm-orthophotos',type=Path)
parser.add_argument('--candidates',required=True,type=Path)
args=parser.parse_args()
ROOT=args.root
input_geo=args.candidates
features=json.loads(input_geo.read_text())['features']
download=json.loads((ROOT/'download-manifest.json').read_text())
coverage={}
results=[]
for entry in download:
    f=ROOT/entry['name']
    with rasterio.open(f) as ds:
        print(f.name,ds.meta,ds.colorinterp,ds.mask_flag_enums, ds.bounds,flush=True)
        if ds.crs is None or ds.transform.is_identity:
            raise RuntimeError(f'No verified CRS/transform in {f}')
        if ds.count<3 or not ds.crs.is_projected: raise RuntimeError('Unexpected imagery format')
        t=Transformer.from_crs('EPSG:4326',ds.crs,always_xy=True)
        px=np.abs(ds.transform.a);py=np.abs(ds.transform.e)
        if abs(px-.06)>.002 or abs(py-.06)>.002: raise RuntimeError(f'Unexpected resolution {px},{py}')
        # Read every raster band; verify that the complete TIFF can decode.
        rgb=ds.read((1,2,3))
        declared_valid=ds.dataset_mask()>0
        nonblack=np.any(rgb!=0,axis=0); del rgb
        usable=declared_valid & nonblack
        ids_bbox=set();ids_center=set();ids_patch=set();ids_declared=set()
        for ft in features:
            prop=ft['properties']; fid=prop['id']; x,y=t.transform(*ft['geometry']['coordinates'])
            col,row=~ds.transform*(x,y); c=math.floor(col);r=math.floor(row)
            if not (0<=r<ds.height and 0<=c<ds.width):continue
            ids_bbox.add(fid)
            if declared_valid[r,c]: ids_declared.add(fid)
            if not usable[r,c]:continue
            ids_center.add(fid)
            radius=prop['equivalent_crown_diameter_m']/2
            left=math.floor(col-radius/px);right=math.ceil(col+radius/px)
            top=math.floor(row-radius/py);bottom=math.ceil(row+radius/py)
            full=0<=left<right<=ds.width and 0<=top<bottom<=ds.height and usable[top:bottom,left:right].all()
            if full:
                ids_patch.add(fid)
            prev=coverage.get(fid,{"id":fid,"center_valid":False,"complete_square_in_single_tile":False,"tile":None})
            if not prev["center_valid"] or (full and not prev["complete_square_in_single_tile"]):
                coverage[fid]={"id":fid,"center_valid":True,"complete_square_in_single_tile":bool(full),"tile":entry['name'],"pixel_col":c,"pixel_row":r}
        results.append({**entry,"crs":ds.crs.to_string(),"transform":list(ds.transform)[:6],"bounds":list(ds.bounds),"width":ds.width,"height":ds.height,"resolution_m":[float(px),float(py)],"bands":ds.count,"nodata":ds.nodata,"mask_flags":[[i.name for i in flags] for flags in ds.mask_flag_enums],"declared_valid_pixels":int(declared_valid.sum()),"nonblack_and_mask_valid_pixels":int(usable.sum()),"candidate_centers_inside":len(ids_bbox),"candidate_centers_declared_valid":len(ids_declared),"candidate_centers_nonblack_and_mask_valid":len(ids_center),"candidate_complete_square_single_tile":len(ids_patch)})
        print({k:v for k,v in results[-1].items() if k.startswith('candidate')},flush=True)
        del usable,declared_valid,nonblack
report={"site":"PA-PNM-01","source_doi":"10.60635/C34W2W","source_acquisition_year":2023,"source":"Smithsonian ForestGEO, direct DataONE TIFF directory","source_redistribution_license_verified":False,"source_native_images_redistributed":False,"candidate_geojson_sha256":hashlib.sha256(input_geo.read_bytes()).hexdigest(),"total_pnm_candidates":len(features),"candidate_centers_nonblack_and_mask_valid_unique":len(coverage),"candidate_complete_square_in_single_tile_unique":sum(c['complete_square_in_single_tile'] for c in coverage.values()),"coverage_definition":"Center pixel inside image, valid according to GDAL dataset mask and at least one nonzero RGB channel. Full patch is an axis-aligned square of side CHMv2 equivalent crown diameter, fully contained and nonblack/mask-valid within one native tile; no proof of exact crown shape or species. Cross-tile patches not counted as complete.","species_inference_executed":False,"tiles":results,"covered_candidates":list(coverage.values())}
(ROOT/'coverage.json').write_text(json.dumps(report,indent=2,allow_nan=False))
print(json.dumps({k:v for k,v in report.items() if k not in ('tiles','covered_candidates')},indent=2),flush=True)
