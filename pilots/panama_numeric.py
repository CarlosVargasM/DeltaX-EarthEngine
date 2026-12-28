"""Independent numerical extraction; no raster files. Native cell centers and explicit masks."""
import ee, os, json, sqlite3, math, argparse, time
from pathlib import Path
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

def geometry(master_dir=None):
    """Panama territories of the DeltaX master."""
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine"))
    from territorial_stock import load_territories
    found,_=load_territories(master_dir)
    out={i:unary_union(t["polygons"]) for i,t in found.items() if t["country"]=="PA"}
    assert out and all(g.is_valid and not g.is_empty for g in out.values())
    return out

def workload_tag(source, target):
    """Tag Earth Engine requests for attributable EECU monitoring, without another API call."""
    import hashlib, re
    # Earth Engine accepts 1 to 63 lowercase letters, digits, dashes and underscores.
    tag=re.sub(r"[^a-z0-9_-]", "-", f"deltax-ee-{source}-{target}".lower()).strip("-_")
    if len(tag)>63: tag=tag[:50]+"-"+hashlib.sha256(tag.encode()).hexdigest()[:12]
    ee.data.setWorkloadTag(tag)


QUOTA_EXIT=75  # The daily quota ended: what was stored is valid and the rest is resumed another day


PAUSE_EXIT=76  # Time or disk ran short: what was stored is valid and the rest is resumed another day


class Paused(Exception):
    """The acquisition stops between two complete groups of bands, before the machine is interrupted."""


class Limits:
    """Time and free disk that the acquisition leaves for the final check and the upload of the SQL."""
    def __init__(self,path,seconds=None,free_gb=None):
        self.folder=Path(path).resolve().parent
        self.free_gb=free_gb
        self.end=None if seconds is None else time.monotonic()+seconds

    def free(self):
        import shutil
        return shutil.disk_usage(self.folder).free/1e9

    def check(self):
        if self.end is not None and time.monotonic()>=self.end: raise Paused("time")
        if self.free_gb is not None and self.free()<self.free_gb: raise Paused("disk")


def daily_quota(ex):
    return "daily_eecu_usage_time" in str(ex)


def native_grid(im,band):
    """Use the exact legacy projection response, once per pending band and asset."""
    proj=im.select([band]).projection().getInfo()
    crs=proj.get("crs") or proj.get("wkt")
    if not crs: raise ValueError("Missing native CRS: "+str(proj))
    return crs,tuple(Affine(*proj["transform"]))[:6]


# MODIS uses a code of Earth Engine that PROJ does not know: sinusoidal on the sphere of the product.
LOCAL_CRS={"SR-ORG:6974":"+proj=sinu +lon_0=0 +x_0=0 +y_0=0 +R=6371007.181 +units=m +no_defs"}


def to_native(crs):
    return Transformer.from_crs("EPSG:4326",LOCAL_CRS.get(crs,crs),always_xy=True).transform


def request_crs(crs):
    """Earth Engine receives a code (EPSG:32616, SR-ORG:6974) and a full definition in different fields."""
    import re
    return {"crsCode":crs} if re.fullmatch(r"[A-Za-z-]+:\d+",crs) else {"crsWkt":crs}


def pixel_bounds(geom,crs,coefficients):
    """Window of a geometry in the native grid: first column and row, and the ones after the last."""
    from shapely.ops import transform
    gg=transform(to_native(crs),geom)
    a=~Affine(*coefficients)
    x0,y0,x1,y1=transform(lambda x,y: a*(x,y),gg).bounds
    return math.floor(x0),math.floor(y0),math.ceil(x1),math.ceil(y1)


def image_window(metadata,grid):
    """Window that the band occupies in its native grid, or None when the metadata do not prove it."""
    crs,coefficients=grid
    size=metadata.get("dimensions")
    if not size or metadata.get("crs")!=crs or [float(v) for v in metadata.get("crs_transform") or []]!=[float(v) for v in coefficients]:
        return None
    x,y=metadata.get("origin") or (0,0)
    return x,y,x+size[0],y+size[1]


def outside_image(geom,grid,window):
    """True only when no native pixel of the band can touch the geometry."""
    if window is None: return False
    x0,y0,x1,y1=pixel_bounds(geom,*grid)
    return x1<=window[0] or y1<=window[1] or x0>=window[2] or y0>=window[3]


TILE=128  # Largest side, in native pixels, of a request


def band_expression(im,bands):
    """Unique aliases preserve the original independent values and masks per band.

    addBands does not resample; the requested grid is the common native grid.
    """
    expression=None
    for index,band in enumerate(bands):
        b=im.select([band])
        pair=b.unmask(0,False).rename(f"v{index}").addBands(b.mask().unmask(0,False).rename(f"m{index}"))
        expression=pair if expression is None else expression.addBands(pair)
    return expression


def native_shape(geom,crs,a):
    """Geometry in native pixels and its window: first column and row, and the ones after the last."""
    from shapely.ops import transform
    pix=transform(lambda x,y: (~a)*(x,y),transform(to_native(crs),geom))
    x0,y0,x1,y1=pix.bounds
    return pix,(math.floor(x0),math.floor(y0),math.ceil(x1),math.ceil(y1))


def touched_cells(pg,x,y,w,h):
    """Native cells of a window that touch the prepared geometry: (column, row), by rows."""
    from shapely.geometry import Polygon
    return [(x+j,y+i) for i in range(h) for j in range(w)
            if pg.intersects(Polygon([(x+j,y+i),(x+j+1,y+i),(x+j+1,y+i+1),(x+j,y+i+1)]))]


def request_window(expression,a,crs,x,y,w,h):
    aa=a*Affine.translation(x,y)
    return ee.data.computePixels({"expression":expression,"fileFormat":"NUMPY_NDARRAY","grid":{"dimensions":{"width":w,"height":h},"affineTransform":{"scaleX":aa.a,"shearX":aa.b,"translateX":aa.c,"shearY":aa.d,"scaleY":aa.e,"translateY":aa.f},**request_crs(crs)}})


def register_grid(db,crs,a):
    import hashlib
    gridid=hashlib.sha256(json.dumps([crs,list(a)[:6]]).encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO grid VALUES(?,?,?)",(gridid,crs,json.dumps(list(a)[:6])))
    return gridid


def forget(db,tid,source,asset,bands):
    for band in bands:
        db.execute("DELETE FROM observation WHERE territory=? AND source=? AND asset=? AND band=?",(tid,source,asset,band))


def store_cells(db,tid,source,asset,bands,gridid,arr,cells,x,y,stats):
    """Store the cells of a territory from a window whose first pixel is (x, y)."""
    for index,band in enumerate(bands):
        values,masks=arr[f"v{index}"],arr[f"m{index}"]
        db.execute("INSERT OR REPLACE INTO variable VALUES(?,?,?,?,?)",(source,asset,band,gridid,str(values.dtype)))
        rows=[]
        for c,r in cells:
            v=values[r-y,c-x].item()
            ok=bool(masks[r-y,c-x]>0 and math.isfinite(v))
            rows.append((tid,source,asset,band,gridid,c,r,v if ok else None,int(ok)))
            stats[band][0]+=1;stats[band][1]+=int(ok)
        db.executemany("INSERT INTO observation VALUES(?,?,?,?,?,?,?,?,?)",rows)


def fetch_bands(db,tid,geom,source,asset,im,bands,grid):
    """Fetch same-grid bands together; preserve each native sample, mask, dtype and SQL key.

    The caller owns the transaction. Unlike the former implementation, a tile that has
    no intersecting native cell is never sent to Earth Engine. All boundary-touching
    cells still use the same polygon-intersection predicate.
    """
    from shapely.geometry import box
    from shapely.prepared import prep
    crs,coefficients=grid
    a=Affine(*coefficients)
    gridid=register_grid(db,crs,a)
    pix,(x0,y0,x1,y1)=native_shape(geom,crs,a)
    pg=prep(pix)
    stats={band:[0,0] for band in bands}
    forget(db,tid,source,asset,bands)
    expression=band_expression(im,bands)
    workload_tag(source,tid)
    requests=skipped=0
    for y in range(y0,y1,TILE):
        for x in range(x0,x1,TILE):
            w,h=min(TILE,x1-x),min(TILE,y1-y)
            cells=touched_cells(pg,x,y,w,h) if pg.intersects(box(x,y,x+w,y+h)) else []
            if not cells:
                skipped+=1
                continue
            arr=request_window(expression,a,crs,x,y,w,h)
            requests+=1
            store_cells(db,tid,source,asset,bands,gridid,arr,cells,x,y,stats)
    print("EE_REQUESTS",json.dumps({"territory":tid,"source":source,"asset":asset,"bands":bands,
                                     "compute_pixels":requests,"empty_tiles_skipped":skipped}),flush=True)
    return {band:tuple(counts) for band,counts in stats.items()}


def shared_layout(geoms,tids,grid):
    """Window that holds several territories in one request and the cells of each one, or None.

    Only coarse grids: when the territories do not fit in one window, each one is requested alone.
    """
    from shapely.prepared import prep
    if len(tids)<2: return None
    crs,coefficients=grid
    a=Affine(*coefficients)
    shapes={tid:native_shape(geoms[tid],crs,a) for tid in tids}
    windows=[window for _,window in shapes.values()]
    x0,y0=min(w[0] for w in windows),min(w[1] for w in windows)
    x1,y1=max(w[2] for w in windows),max(w[3] for w in windows)
    if x1-x0>TILE or y1-y0>TILE: return None
    cells={tid:touched_cells(prep(pix),w[0],w[1],w[2]-w[0],w[3]-w[1]) for tid,(pix,w) in shapes.items()}
    return (x0,y0,x1-x0,y1-y0),cells


def fetch_shared(db,layout,source,asset,im,bands,grid):
    """One request for the territories of a shared layout: the same rows that separate requests store."""
    crs,coefficients=grid
    a=Affine(*coefficients)
    (x,y,w,h),cells=layout
    gridid=register_grid(db,crs,a)
    workload_tag(source,"shared")
    arr=request_window(band_expression(im,bands),a,crs,x,y,w,h)
    result={}
    for tid,own in cells.items():
        stats={band:[0,0] for band in bands}
        forget(db,tid,source,asset,bands)
        store_cells(db,tid,source,asset,bands,gridid,arr,own,x,y,stats)
        result[tid]={band:tuple(counts) for band,counts in stats.items()}
    print("EE_REQUESTS",json.dumps({"territories":len(cells),"source":source,"asset":asset,"bands":bands,
                                     "compute_pixels":1,"window":[w,h]}),flush=True)
    return result


def fetch_band(db,tid,geom,source,asset,im,band):
    """Compatibility entry point for independent single-band callers."""
    workload_tag(source,tid)
    return fetch_bands(db,tid,geom,source,asset,im,[band],native_grid(im,band))[band]


def extract_asset(db,geoms,source,asset,im,bands,metadata=None,limits=None,layouts=None):
    """Reuse successful band records, group only exact-grid pending bands and commit atomically.

    An ordinary mixed-band Earth Engine error falls back to independent bands.
    A daily quota rejection is propagated without another request; it is not counted as a
    failure, and carries in other_failures the real ones that came before it.
    With the metadata of the bands, a territory outside the image is recorded as done with
    zero expected cells, without any request: the image has no pixel there.
    The metadata also avoid asking the projection of every band: it is asked once for each
    different grid of the image and reused only when the answer is the one of the metadata.
    Territories that fit in one window of the grid share a request; if it fails, each one is
    requested alone. layouts keeps their cells between the images of a source.
    """
    metadata=metadata or {}
    layouts={} if layouts is None else layouts
    done={(tid,band) for tid,band in db.execute(
        "SELECT territory,band FROM progress WHERE source=? AND asset=? AND status='done'",(source,asset))}
    pending={tid:[band for band in bands if (tid,band) not in done] for tid in geoms}
    failed=0

    def record_error(tid,band,ex):
        nonlocal failed
        failed+=not daily_quota(ex)
        db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"error",None,None,str(ex)[:2000]))
        db.commit()
        print("ERROR",tid,source,asset,band,str(ex)[:400],flush=True)

    groups={};known={}
    workload_tag(source,"projection")
    for band in bands:
        targets=[tid for tid in geoms if band in pending[tid]]
        if not targets: continue
        described=metadata.get(band,{})
        key=(described.get("crs"),tuple(described.get("crs_transform") or ()))
        try:
            grid=known.get(key) or native_grid(im,band)
            if (grid[0],tuple(grid[1]))==key: known[key]=grid
        except Exception as ex:
            for tid in targets: record_error(tid,band,ex)
            if daily_quota(ex):
                ex.other_failures=failed
                raise
            continue
        groups.setdefault((grid,image_window(metadata.get(band,{}),grid)),[]).append(band)

    def process(tid,group,grid,window=None):
        try:
            if outside_image(geoms[tid],grid,window):
                for band in group:
                    db.execute("DELETE FROM observation WHERE territory=? AND source=? AND asset=? AND band=?",(tid,source,asset,band))
                    db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"done",0,0,None))
                db.commit()
                print("OUTSIDE_IMAGE",tid,source,asset,group,flush=True)
                return
            counts=fetch_bands(db,tid,geoms[tid],source,asset,im,group,grid)
            for band,(e,v) in counts.items():
                db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"done",e,v,None))
            db.commit()
            for band,(e,v) in counts.items(): print("DONE",tid,source,asset,band,e,v,flush=True)
        except Exception as ex:
            db.rollback()
            if daily_quota(ex):
                for band in group: record_error(tid,band,ex)
                ex.other_failures=failed
                raise
            if len(group)>1 and isinstance(ex,ee.EEException):
                print("EE_GROUP_FALLBACK",tid,source,asset,group,str(ex)[:400],flush=True)
                for band in group: process(tid,[band],grid)
            else:
                for band in group: record_error(tid,band,ex)

    def process_shared(tids,group,grid,window):
        """Territories whose bands were stored with one request; none when they must be requested alone."""
        try:
            tids=tuple(tid for tid in tids if not outside_image(geoms[tid],grid,window))
            if (grid,tids) not in layouts: layouts[grid,tids]=shared_layout(geoms,tids,grid)
            if layouts[grid,tids] is None: return ()
            counts=fetch_shared(db,layouts[grid,tids],source,asset,im,group,grid)
            db.executemany("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",
                           [(tid,source,asset,band,"done",e,v,None) for tid in tids for band,(e,v) in counts[tid].items()])
            db.commit()
            for tid in tids:
                for band,(e,v) in counts[tid].items(): print("DONE",tid,source,asset,band,e,v,flush=True)
            return tids
        except Exception as ex:
            db.rollback()
            if daily_quota(ex):
                for tid in tids:
                    for band in group: record_error(tid,band,ex)
                ex.other_failures=failed
                raise
            print("EE_SHARED_FALLBACK",source,asset,group,str(ex)[:400],flush=True)
            return ()

    def check_limits():
        if limits is None: return
        try: limits.check()
        except Paused as ex:
            ex.other_failures=failed
            raise

    for (grid,window),group in groups.items():
        same={}
        for tid in geoms:
            todo=tuple(band for band in group if band in pending[tid])
            if todo: same.setdefault(todo,[]).append(tid)
        for todo,tids in same.items():
            check_limits()
            stored=process_shared(tids,list(todo),grid,window)
            for tid in tids:
                if tid in stored: continue
                check_limits()
                process(tid,list(todo),grid,window)
    return failed

def wanted_bands(available,wanted,asset):
    """The bands of the image that were asked for, in the order of the image; all of them without a list.

    Some images do not have every band (a Landsat scene without temperature, a radar scene with one
    polarization): what is missing is printed. An image without any of them is an error, not an empty result."""
    if wanted is None:return available
    found=[b for b in available if b in wanted];missing=[b for b in wanted if b not in available]
    if not found:raise ValueError("None of the requested bands is in "+asset+": "+", ".join(wanted))
    if missing:print("BANDS_NOT_IN_IMAGE",asset,missing,flush=True)
    return found
def run(args):
    creds,_=google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine","https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(Request());ee.Initialize(credentials=creds,project=os.environ["GEE_PROJECT_ID"])
    db=db_open(args.output);geoms=geometry()
    for k,g in geoms.items():db.execute("INSERT OR IGNORE INTO territory VALUES(?,?)",(k,json.dumps(mapping(g))))
    db.commit()
    allgeom=ee.Geometry(mapping(unary_union(list(geoms.values()))))
    failed=0;quota=False;paused=None;layouts={}
    limits=Limits(args.output,getattr(args,"max_seconds",None),getattr(args,"min_free_gb",None))
    print("DISK_FREE_GB",round(limits.free(),1),flush=True)
    for source,kind,coll in SOURCES:
        if args.source and source!=args.source:continue
        try:
            workload_tag(source,"catalog")
            if kind=="S": imgs=[ee.Image(coll)]
            else:
                c=ee.ImageCollection(coll).filterBounds(allgeom)
                if kind=="C":c=c.filterDate(args.start,args.end)
                # Static tiled products retain all intersecting tiles; annual products latest date.
                else:
                    if source not in ("dem_copernicus","dem_alos"):
                        c=c.filterDate("1900-01-01",args.end)
                        newest=c.aggregate_max("system:time_start").getInfo()
                        if newest is not None:c=c.filter(ee.Filter.eq("system:time_start",newest))
                c=c.sort("system:time_start",False)
                n=c.size().getInfo(); ids=c.aggregate_array("system:index").getInfo()
                if len(ids)!=n or len(set(ids))!=n:raise ValueError("nonunique or missing image indexes")
                imgs=[ee.Image(f"{coll}/{i}") for i in ids]  # By identifier: no request repeats the catalogue search
            if not imgs:
                for tid in geoms:db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,"","", "no_acquisition",0,0,None))
                db.commit()
            for im in imgs:
                limits.check()
                workload_tag(source,"metadata")
                info=im.getInfo(); props=info.get("properties",{})
                asset=info.get("id") or props.get("system:index") or coll
                stamp=props.get("system:time_start")
                db.execute("INSERT OR IGNORE INTO acquisition VALUES(?,?,?,?,?,?)",(source,asset,str(stamp) if stamp is not None else None,kind,coll,json.dumps(props,default=str)))
                db.commit()
                bands=wanted_bands([b["id"] for b in info["bands"]],getattr(args,"bands",None),asset)
                failed+=extract_asset(db,geoms,source,asset,im,bands,{b["id"]:b for b in info["bands"]},limits,layouts)
        except Paused as ex:
            failed+=getattr(ex,"other_failures",0);paused=str(ex)
            print("PAUSED",source,paused,"free_gb",round(limits.free(),1),"sql_gb",round(Path(args.output).stat().st_size/1e9,2),flush=True)
            break
        except Exception as ex:
            quota=daily_quota(ex)
            failed+=getattr(ex,"other_failures",0) if quota else 1
            for tid in geoms:db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,"","","error",None,None,str(ex)[:2000]))
            db.commit();print("SOURCE_ERROR",source,str(ex)[:400],flush=True)
            if quota: break
    print("SQL_INTEGRITY",db.execute("PRAGMA integrity_check").fetchone(),flush=True)
    print("SUMMARY",db.execute("SELECT territory,status,count(*),sum(expected),sum(valid) FROM progress GROUP BY territory,status").fetchall(),flush=True)
    db.close()
    if failed:raise SystemExit(1)
    if quota:raise SystemExit(QUOTA_EXIT)
    if paused:raise SystemExit(PAUSE_EXIT)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--start",default="2026-11-01");p.add_argument("--end",default="2026-12-01");p.add_argument("--source",choices=[s[0] for s in SOURCES]);p.add_argument("--output",default="panama.sqlite");run(p.parse_args())

