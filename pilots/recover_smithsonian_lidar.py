"""Recover only verified Smithsonian numeric LiDAR files for the authorized PNM polygon."""
import argparse,hashlib,json,sqlite3,requests
from pathlib import Path
import numpy as np
from pyproj import CRS,Transformer
from shapely.geometry import shape
from shapely.ops import unary_union
from shapely import intersects_xy
import laspy,rasterio
from rasterio.windows import Window
SOURCES={
"45625290":("PAN_2023_660000_994500.laz",5866996,"point_cloud"),
"45624741":("PAN_2023_659500_994000.laz",548967,"point_cloud"),
"45624945":("PAN_2023_659500_994500.laz",1231186,"point_cloud"),
"45625716":("PAN_2023_660000_994000.laz",3862323,"point_cloud"),
"45630669":("PNM_2023_05_26_chm.tif",None,"canopy_height"),
"45629502":("PNM_2023_05_26_dsm.tif",None,"surface"),
"45630651":("PNM_2023_05_26_dtm.tif",None,"terrain")}
TID="PA-PNM-01"
def js(v):return json.dumps(v,default=str,ensure_ascii=False,allow_nan=False)
def download(id,path):
    with requests.get("https://ndownloader.figshare.com/files/"+id,stream=True,timeout=(30,180)) as r:
        r.raise_for_status()
        with path.open("wb") as f:
            for b in r.iter_content(1024*1024):
                if b:f.write(b)
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument("id",choices=SOURCES);a=p.parse_args()
    name,expected,kind=SOURCES[a.id];original=Path(name);out=Path("smithsonian-"+a.id+".sqlite")
    raw=Path("pilots/panama_nov2026.geojson").read_bytes()
    geom=unary_union([shape(f["geometry"]) for f in json.loads(raw)["features"] if f["properties"]["territory_id_proposed"]==TID])
    if geom.is_empty or not geom.is_valid:raise ValueError("Invalid approved polygon")
    sha=download(a.id,original)
    db=sqlite3.connect(out)
    db.executescript("""CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,kind TEXT,territory TEXT,acquisition TEXT,url TEXT,sha256 TEXT,bytes INTEGER,scope_sha256 TEXT,metadata TEXT);
CREATE TABLE point(native_index INTEGER PRIMARY KEY,x_raw INTEGER,y_raw INTEGER,z_raw INTEGER,intensity INTEGER,classification INTEGER,gps_time REAL,native_record BLOB NOT NULL);
CREATE TABLE cell(band INTEGER,row INTEGER,col INTEGER,raw_value BLOB NOT NULL,valid INTEGER NOT NULL,PRIMARY KEY(band,row,col));""")
    try:
        count=0;total=0
        if kind=="point_cloud":
            with laspy.open(original) as src:
                h=src.header;crs=h.parse_crs()
                if crs is None:raise ValueError("Missing source CRS")
                if h.point_count!=expected:raise ValueError("Catalogue point count mismatch")
                trans=Transformer.from_crs(crs,4326,always_xy=True)
                meta={"crs":crs.to_wkt(),"scales":list(h.scales),"offsets":list(h.offsets),"point_format":h.point_format.id,"record_dtype":h.point_format.dtype().descr,"dimensions":list(h.point_format.dimension_names),"point_count":h.point_count,"version":str(h.version),"creation_date":str(h.creation_date),"date_precision":"year; exact flight day not asserted for LAZ"}
                for chunk in src.chunk_iterator(100000):
                    lon,lat=trans.transform(np.asarray(chunk.x),np.asarray(chunk.y))
                    indices=np.flatnonzero(intersects_xy(geom,lon,lat))
                    db.executemany("INSERT INTO point VALUES(?,?,?,?,?,?,?,?)",((total+int(i),int(chunk.X[i]),int(chunk.Y[i]),int(chunk.Z[i]),int(chunk.intensity[i]),int(chunk.classification[i]),float(chunk.gps_time[i]),chunk.array[i].tobytes()) for i in indices))
                    count+=len(indices);total+=len(chunk);db.commit()
                if total!=expected:raise ValueError("Incomplete LAZ recovery")
        else:
            with rasterio.open(original) as src:
                if src.crs is None:raise ValueError("Missing raster CRS")
                trans=Transformer.from_crs(src.crs,4326,always_xy=True)
                meta={"crs":src.crs.to_wkt(),"transform":list(src.transform),"dtypes":list(src.dtypes),"shape":[src.count,src.height,src.width],"nodata":[str(v) for v in src.nodatavals],"scales":list(src.scales),"offsets":list(src.offsets),"tags":src.tags()}
                for _,w in src.block_windows(1):
                    rr,cc=np.indices((int(w.height),int(w.width)));rr+=int(w.row_off);cc+=int(w.col_off)
                    aa,bb,cc0,dd,ee,ff=tuple(src.transform)[:6]
                    x=aa*(cc+.5)+bb*(rr+.5)+cc0;y=dd*(cc+.5)+ee*(rr+.5)+ff
                    lon,lat=trans.transform(x,y)
                    ii,jj=np.where(intersects_xy(geom,lon,lat))
                    for band in range(1,src.count+1):
                        values=src.read(band,window=w);mask=src.read_masks(band,window=w)
                        db.executemany("INSERT INTO cell VALUES(?,?,?,?,?)",((band,int(rr[i,j]),int(cc[i,j]),values[i:i+1,j:j+1].tobytes(),int(mask[i,j]!=0)) for i,j in zip(ii,jj)))
                        count+=int(np.count_nonzero(mask[ii,jj]));total+=len(ii)
                    db.commit()
        db.execute("INSERT INTO source VALUES(?,?,?,?,?,?,?,?,?,?)",(a.id,name,kind,TID,"2023" if kind=="point_cloud" else "2023-05-26","https://ndownloader.figshare.com/files/"+a.id,sha,original.stat().st_size,hashlib.sha256(raw).hexdigest(),js(meta)))
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):raise ValueError("SQL integrity failed")
        if count==0:raise ValueError("No valid observations inside polygon")
        Path("smithsonian-"+a.id+".json").write_text(js({"id":a.id,"source":name,"kind":kind,"territory":TID,"valid_inside":count,"total_processed":total,"sha256":sha,"status":"verified"}))
        print("VERIFIED",name,count,total,sha,flush=True)
    finally:db.close()
if __name__=="__main__":main()
