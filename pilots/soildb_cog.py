"""Read windows of original OpenLandMap Soildb COGs without Earth Engine."""
import argparse, csv, io, json, os
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import urlopen
import numpy as np
import rasterio
from rasterio.mask import mask
from rasterio.warp import transform_geom
from shapely.geometry import mapping
from territorial_date_download import territories

CATALOG="https://raw.githubusercontent.com/openlandmap/soildb/main/tables/OpenLandMap_soildb_COGS.csv"
PROPERTIES={"socd","soc","ph.h2o","bd.core","sand","silt","clay"}
DEPTHS={"0..30cm","30..60cm","60..100cm"}
def catalog():
    with urlopen(CATALOG,timeout=30) as response:
        rows=list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
    rows=[r for r in rows if r["property"] in PROPERTIES and r["depth_interval"] in DEPTHS and r["year_interval"]=="2020-2022" and ((r["type"]=="mean" and r["Resolution"]=="30m") or (r["type"] in ("p0.16","p0.84") and r["Resolution"]=="120m"))]
    assert len(rows)==63 and len({(r["property"],r["depth_interval"],r["type"]) for r in rows})==63
    assert all(r["s3 paths"].startswith("https://s3.opengeohub.org/global-soil/") and r["s3 paths"].endswith(".tif") for r in rows)
    return rows

def extract(src, geom, path, meta):
    transformed=transform_geom("EPSG:4326",src.crs,geom)
    arr,aff=mask(src,[transformed],crop=True,all_touched=True,filled=False,indexes=1)
    valid=~np.ma.getmaskarray(arr)&np.isfinite(arr.data)
    native=arr.data[valid].astype("float64")
    path.parent.mkdir(parents=True,exist_ok=True)
    with rasterio.open(path,"w",driver="GTiff",height=arr.shape[0],width=arr.shape[1],count=1,dtype=arr.dtype,crs=src.crs,transform=aff,compress="deflate",nodata=src.nodata) as dst:
        dst.write(np.where(valid,arr.data,src.nodata if src.nodata is not None else 0),1)
        dst.write_mask(valid.astype("uint8")*255)
        dst.update_tags(source=meta["s3 paths"],license="CC-BY-4.0",period=meta["year_interval"],depth=meta["depth_interval"],statistic=meta["type"],source_scaler=meta["scaler"] or "1")
    stats={"status":"ok" if native.size else "no_data","valid_cells":int(native.size),"raw_unit":meta["unit"],"provider_scaler":float(meta["scaler"] or 1),"raw_min":float(native.min()) if native.size else None,"raw_max":float(native.max()) if native.size else None,"raw_mean":float(native.mean()) if native.size else None,"native_crs":str(src.crs),"native_transform":list(aff)[:6],"asset":meta["s3 paths"]}
    # Preserve catalog scaling explicitly. Bulk-density metadata unit/scaler are ambiguous:
    # keep raw values only until metadata is independently resolved.
    if native.size and meta["property"]!="bd.core":
        stats["mean"]=stats["raw_mean"]*stats["provider_scaler"]
        stats["unit"]="pH" if meta["property"]=="ph.h2o" else meta["unit"]
    return stats

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--territory",action="append",help="Master ID; repeatable. Default: every territory");a=p.parse_args();out=a.out;out.mkdir(parents=True,exist_ok=True)
    geoms={**territories("SV","mrv/engine"),**territories("PA","mrv/engine")}
    if a.territory:
        unknown=set(a.territory)-set(geoms)
        if unknown:raise SystemExit("Not in the master: "+", ".join(sorted(unknown)))
        geoms={k:geoms[k] for k in a.territory}
    report={"schema_version":1,"source":"OpenLandMap-soildb","catalog":CATALOG,"citation":"https://doi.org/10.5194/essd-2025-336","license":"CC-BY-4.0","period":"2020-2022","created_at":datetime.now(timezone.utc).isoformat(),"territories":{k:{"layers":{}} for k in geoms}}
    failures=0
    for meta in catalog():
        layer=meta["property"]+"_"+meta["depth_interval"]+"_"+meta["type"]
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",GDAL_HTTP_TIMEOUT="60",GDAL_HTTP_MAX_RETRY="1"):
            try:
                with rasterio.open(meta["s3 paths"]) as src:
                    for tid,g in geoms.items():
                        try:
                            result=extract(src,mapping(g),out/"rasters"/tid/(layer+".tif"),meta)
                            print("DONE",tid,layer,result["valid_cells"],flush=True)
                        except Exception as ex:
                            failures+=1;result={"status":"error","error_type":type(ex).__name__};print("ERROR",tid,layer,str(ex)[:250],flush=True)
                        report["territories"][tid]["layers"][layer]={**result,"property":meta["property"],"depth_interval":meta["depth_interval"],"statistic":meta["type"],"resolution":meta["Resolution"]}
            except Exception as ex:
                failures+=len(geoms);print("ASSET_ERROR",layer,str(ex)[:300],flush=True)
                for tid in geoms:report["territories"][tid]["layers"][layer]={"status":"error","property":meta["property"],"depth_interval":meta["depth_interval"],"statistic":meta["type"],"resolution":meta["Resolution"],"asset":meta["s3 paths"],"error_type":type(ex).__name__}
        (out/"soildb-30m.json").write_text(json.dumps(report,ensure_ascii=False,allow_nan=False))
    print("ERRORS",failures,flush=True)
    if failures:raise SystemExit(1)
if __name__=="__main__":main()
