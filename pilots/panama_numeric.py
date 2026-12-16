"""Independent numerical extraction; no raster files. Native cell centers and explicit masks."""
import ee, os, json, sqlite3, math, argparse, time
from pathlib import Path
from collections import defaultdict
from shapely.geometry import shape, mapping
from shapely.ops import unary_union
from pyproj import Transformer
from affine import Affine
import numpy as np
import google.auth
from google.auth.transport.requests import Request

# C = dated collection, S = static image, L = latest available collection before end.
SOURCES = [
("era5_land","C","ECMWF/ERA5_LAND/HOURLY"),
("era5_daily","C","ECMWF/ERA5/DAILY"),
("chirps","C","UCSB-CHG/CHIRPS/DAILY"),
("gpm","C","NASA/GPM_L3/IMERG_V07"),
("s2_l1","C","COPERNICUS/S2_HARMONIZED"),
("s2_l2","C","COPERNICUS/S2_SR_HARMONIZED"),
("s2_cloud","C","COPERNICUS/S2_CLOUD_PROBABILITY"),
("s1","C","COPERNICUS/S1_GRD"),
("landsat8","C","LANDSAT/LC08/C02/T1_L2"),
("landsat9","C","LANDSAT/LC09/C02/T1_L2"),
("dynamic_world","C","GOOGLE/DYNAMICWORLD/V1"),
("gedi_biomass","C","LARSE/GEDI/GEDI04_A_002_MONTHLY"),
("gedi_height","C","LARSE/GEDI/GEDI02_A_002_MONTHLY"),
("gedi_canopy","C","LARSE/GEDI/GEDI02_B_002_MONTHLY"),
("modis_lst","C","MODIS/061/MOD11A1"),
("modis_veg","C","MODIS/061/MOD13Q1"),
("modis_lai","C","MODIS/061/MCD15A3H"),
("modis_gpp","C","MODIS/061/MOD17A2HGF"),
("modis_et","C","MODIS/061/MOD16A2GF"),
("modis_fire","C","MODIS/061/MCD64A1"),
("smap","C","NASA/SMAP/SPL3SMP_E/006"),
("s5_co","C","COPERNICUS/S5P/OFFL/L3_CO"),
("s5_no2","C","COPERNICUS/S5P/OFFL/L3_NO2"),
("s5_so2","C","COPERNICUS/S5P/OFFL/L3_SO2"),
("s5_ch4","C","COPERNICUS/S5P/OFFL/L3_CH4"),
("s5_o3","C","COPERNICUS/S5P/OFFL/L3_O3"),
("s5_hcho","C","COPERNICUS/S5P/OFFL/L3_HCHO"),
("s5_aerosol","C","COPERNICUS/S5P/OFFL/L3_AER_AI"),
("s5_aerosol_height","C","COPERNICUS/S5P/OFFL/L3_AER_LH"),
("s5_cloud","C","COPERNICUS/S5P/OFFL/L3_CLOUD"),
("dem_copernicus","L","COPERNICUS/DEM/GLO30"),
("dem_srtm","S","USGS/SRTMGL1_003"),
("dem_nasa","S","NASA/NASADEM_HGT/001"),
("dem_alos","L","JAXA/ALOS/AW3D30/V3_2"),
("hydro","S","MERIT/Hydro/v1_0_1"),
("surface_water","S","JRC/GSW1_4/GlobalSurfaceWater"),
("forest","S","UMD/hansen/global_forest_change_2025_v1_13"),
("worldcover","L","ESA/WorldCover/v200"),
("population","L","WorldPop/GP/100m/pop"),
("lights","C","NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG"),
("sea_temp","C","NOAA/CDR/OISST/V2_1"),
("soil_carbon","S","projects/soilgrids-isric/soc_mean"),
("soil_density","S","projects/soilgrids-isric/bdod_mean"),
("soil_sand","S","projects/soilgrids-isric/sand_mean"),
("soil_silt","S","projects/soilgrids-isric/silt_mean"),
("soil_clay","S","projects/soilgrids-isric/clay_mean"),
("soil_ph","S","projects/soilgrids-isric/phh2o_mean"),
("soil_nitrogen","S","projects/soilgrids-isric/nitrogen_mean"),
("soil_cec","S","projects/soilgrids-isric/cec_mean"),
("soil_fragments","S","projects/soilgrids-isric/cfvo_mean"),
("soil_stock","S","projects/soilgrids-isric/ocs_mean"),
]
def db_open(path):
    db=sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS territory(id TEXT PRIMARY KEY,geometry TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS acquisition(source TEXT,asset TEXT,stamp TEXT,kind TEXT,collection TEXT,metadata TEXT,PRIMARY KEY(source,asset));
    CREATE TABLE IF NOT EXISTS grid(id TEXT PRIMARY KEY,crs TEXT,transform TEXT);
    CREATE TABLE IF NOT EXISTS variable(source TEXT,asset TEXT,band TEXT,grid TEXT,dtype TEXT,PRIMARY KEY(source,asset,band));
    CREATE TABLE IF NOT EXISTS observation(territory TEXT,source TEXT,asset TEXT,band TEXT,grid TEXT,col INTEGER,row INTEGER,value NUMERIC,valid INTEGER NOT NULL,PRIMARY KEY(territory,source,asset,band,grid,col,row));
    CREATE TABLE IF NOT EXISTS progress(territory TEXT,source TEXT,asset TEXT,band TEXT,status TEXT,expected INTEGER,valid INTEGER,error TEXT,PRIMARY KEY(territory,source,asset,band));
    """)
    return db

def geometry():
    grouped=defaultdict(list)
    for f in json.loads(Path("pilots/panama_nov2026.geojson").read_text())["features"]:
        grouped[f["properties"]["territory_id_proposed"]].append(shape(f["geometry"]))
    assert set(grouped)=={"PA-BIOMUSEO-01","PA-PNM-01","PA-ANCON-01"}
    out={k:unary_union(v) for k,v in grouped.items()}
    assert all(g.is_valid and not g.is_empty for g in out.values())
    return out

def fetch_band(db,tid,geom,source,asset,im,band):
    import hashlib
    proj=im.select([band]).projection().getInfo()
    crs=proj.get("crs") or proj.get("wkt")
    if not crs: raise ValueError("Missing native CRS: "+str(proj))
    a=Affine(*proj["transform"])
    gridid=hashlib.sha256(json.dumps([crs,list(a)[:6]]).encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO grid VALUES(?,?,?)",(gridid,crs,json.dumps(list(a)[:6])))
    # Use source grid exactly. Select cells intersecting polygon, including coarse cells.
    from shapely.ops import transform
    from shapely.geometry import Polygon
    from shapely.prepared import prep
    gg=transform(Transformer.from_crs("EPSG:4326",crs,always_xy=True).transform,geom)
    pix=transform(lambda x,y: (~a)*(x,y),gg)
    x0,y0,x1,y1=pix.bounds
    x0,y0,x1,y1=math.floor(x0),math.floor(y0),math.ceil(x1),math.ceil(y1)
    pg=prep(pix)
    expected=valid=0
    db.execute("DELETE FROM observation WHERE territory=? AND source=? AND asset=? AND band=?",(tid,source,asset,band))
    for y in range(y0,y1,128):
        for x in range(x0,x1,128):
            w,h=min(128,x1-x),min(128,y1-y)
            aa=a*Affine.translation(x,y)
            b=im.select([band])
            expression=b.unmask(0,False).rename("v").addBands(b.mask().unmask(0,False).rename("valid"))
            arr=ee.data.computePixels({"expression":expression,"fileFormat":"NUMPY_NDARRAY","grid":{"dimensions":{"width":w,"height":h},"affineTransform":{"scaleX":aa.a,"shearX":aa.b,"translateX":aa.c,"shearY":aa.d,"scaleY":aa.e,"translateY":aa.f},**({"crsWkt":crs} if not crs.startswith("EPSG:") else {"crsCode":crs})}})
            db.execute("INSERT OR REPLACE INTO variable VALUES(?,?,?,?,?)",(source,asset,band,gridid,str(arr["v"].dtype)))
            rows=[]
            for i in range(h):
                for j in range(w):
                    c,r=x+j,y+i
                    if not pg.intersects(Polygon([(c,r),(c+1,r),(c+1,r+1),(c,r+1)])):continue
                    v=arr["v"][i,j].item()
                    ok=bool(arr["valid"][i,j]>0 and math.isfinite(v))
                    rows.append((tid,source,asset,band,gridid,c,r,v if ok else None,int(ok)))
                    expected+=1;valid+=int(ok)
            db.executemany("INSERT INTO observation VALUES(?,?,?,?,?,?,?,?,?)",rows)
    return expected,valid

GEDI_PRIMARY = {"gedi_biomass":"agbd","gedi_height":"rh98","gedi_canopy":"cover"}

def run(args):
    creds,_=google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine","https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(Request());ee.Initialize(credentials=creds,project=os.environ["GEE_PROJECT_ID"])
    db=db_open(args.output);geoms=geometry()
    for k,g in geoms.items():db.execute("INSERT OR IGNORE INTO territory VALUES(?,?)",(k,json.dumps(mapping(g))))
    db.commit()
    allgeom=ee.Geometry(mapping(unary_union(list(geoms.values()))))
    failed=0
    for source,kind,coll in SOURCES:
        if args.source and source!=args.source:continue
        history=source in GEDI_PRIMARY and bool(args.gedi_history_start)
        covered=set()
        try:
            if kind=="S": imgs=[ee.Image(coll)]
            else:
                c=ee.ImageCollection(coll).filterBounds(allgeom)
                if kind=="C":c=c.filterDate(args.gedi_history_start if history else args.start,args.end)
                # Static tiled products retain all intersecting tiles; annual products latest date.
                else:
                    if source not in ("dem_copernicus","dem_alos"):
                        c=c.filterDate("1900-01-01",args.end)
                        newest=c.aggregate_max("system:time_start").getInfo()
                        if newest is not None:c=c.filter(ee.Filter.eq("system:time_start",newest))
                c=c.sort("system:time_start",False)
                n=c.size().getInfo(); ids=c.aggregate_array("system:index").getInfo()
                if len(ids)!=n or len(set(ids))!=n:raise ValueError("nonunique or missing image indexes")
                imgs=[ee.Image(c.filter(ee.Filter.eq("system:index",i)).first()) for i in ids]
            if not imgs:
                for tid in geoms:db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,"","", "no_acquisition",0,0,None))
                db.commit()
            for im in imgs:
                if history and covered==set(geoms):break
                info=im.getInfo(); props=info.get("properties",{})
                asset=info.get("id") or props.get("system:index") or coll
                stamp=props.get("system:time_start")
                db.execute("INSERT OR IGNORE INTO acquisition VALUES(?,?,?,?,?,?)",(source,asset,str(stamp) if stamp is not None else None,kind,coll,json.dumps(props,default=str)))
                db.commit()
                bands=[b["id"] for b in info["bands"]]
                if history and GEDI_PRIMARY[source] not in bands:raise ValueError("Missing GEDI science band")
                for band in bands:
                    for tid,g in geoms.items():
                        if history and tid in covered:continue
                        old=db.execute("SELECT status FROM progress WHERE territory=? AND source=? AND asset=? AND band=?",(tid,source,asset,band)).fetchone()
                        if old and old[0]=="done":continue
                        try:
                            e,v=fetch_band(db,tid,g,source,asset,im,band)
                            db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"done",e,v,None));db.commit()
                            print("DONE",tid,source,asset,band,e,v,flush=True)
                        except Exception as ex:
                            db.rollback();failed+=1
                            db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"error",None,None,str(ex)[:2000]));db.commit()
                            print("ERROR",tid,source,asset,band,str(ex)[:400],flush=True)
                            if "daily_eecu_usage_time" in str(ex): raise
                if history:
                    for tid in set(geoms)-covered:
                        hit=db.execute("SELECT valid FROM progress WHERE territory=? AND source=? AND asset=? AND band=? AND status='done'",(tid,source,asset,GEDI_PRIMARY[source])).fetchone()
                        if hit and hit[0]>0:
                            covered.add(tid)
                            print("GEDI_LATEST_WITH_VALID_CELLS",tid,source,asset,hit[0],flush=True)
            if history:
                for tid in set(geoms)-covered:
                    print("GEDI_NO_VALID_SCIENCE_CELL_IN_WINDOW",tid,source,args.gedi_history_start,args.end,flush=True)
        except Exception as ex:
            failed+=1
            for tid in geoms:db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,"","","error",None,None,str(ex)[:2000]))
            db.commit();print("SOURCE_ERROR",source,str(ex)[:400],flush=True)
            if "daily_eecu_usage_time" in str(ex): break
    print("SQL_INTEGRITY",db.execute("PRAGMA integrity_check").fetchone(),flush=True)
    print("SUMMARY",db.execute("SELECT territory,status,count(*),sum(expected),sum(valid) FROM progress GROUP BY territory,status").fetchall(),flush=True)
    db.close()
    if failed:raise SystemExit(1)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--start",default="2026-11-01");p.add_argument("--end",default="2026-12-01");p.add_argument("--gedi-history-start",help="Explicit earlier date for GEDI only; newest valid science cells per territory");p.add_argument("--source");p.add_argument("--output",default="panama.sqlite");run(p.parse_args())
