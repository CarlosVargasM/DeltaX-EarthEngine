"""Multi-layer exact polygon exports; raw data only, no MRV changes."""
import io, json, math, struct, zlib, zipfile
from datetime import datetime, timezone
from hashlib import sha256
import numpy as np
from shapely.geometry import shape, mapping
from rasterio.io import MemoryFile
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from engine.geotiff import export
from engine.catalog import describe

def polygon(raw):
    if raw.get("type")=="Feature": raw=raw["geometry"]
    g=shape(raw)
    if g.geom_type not in ("Polygon","MultiPolygon") or not g.is_valid or g.is_empty or not g.area:raise ValueError("Invalid polygon")
    w,s,e,n=g.bounds
    if not (-180<=w<e<=180 and -90<=s<n<=90 and e-w<=6 and n-s<=6):raise ValueError("Invalid extent or exceeds export grid")
    return mapping(g),g.bounds

def png_rgba(a):
    h,w,_=a.shape
    def chunk(k,b):return struct.pack(">I",len(b))+k+b+struct.pack(">I",zlib.crc32(k+b)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(b"\0"+row.tobytes() for row in a)))+chunk(b"IEND",b"")

def clip_tiff(data,aoi,low,high):
    if not math.isfinite(low) or not math.isfinite(high) or low>=high:raise ValueError("Explicit preview range required")
    with MemoryFile(data) as m,m.open() as src:
        if not src.crs or not src.crs.is_projected:raise ValueError("Metric raster required")
        geom=transform_geom("EPSG:4326",src.crs,aoi)
        inside=geometry_mask([geom],out_shape=(src.height,src.width),transform=src.transform,invert=True)
        pixels=src.read(masked=True).astype("float64").filled(np.nan)
        valid=np.isfinite(pixels)&inside[None,:,:]
        pixels[~valid]=np.nan
        t=src.transform
        ha=abs(t.a*t.e-t.b*t.d)/10000
        stats=[]
        for i in range(src.count):
            x=pixels[i][valid[i]]
            stats.append({"band_index":i+1,"valid_count":int(x.size),"sampled_valid_ha":float(x.size*ha),"min":float(x.min()) if x.size else None,"max":float(x.max()) if x.size else None,"mean":float(x.mean()) if x.size else None})
        profile=src.profile.copy();profile.update(dtype="float64",nodata=np.nan,driver="GTiff",compress="deflate")
        with MemoryFile() as out:
            with out.open(**profile) as dst:dst.write(pixels)
            tif=out.read()
        channels=pixels[:3] if src.count>=3 else np.repeat(pixels[:1],3,axis=0)
        rgb=np.nan_to_num(np.clip((channels-low)/(high-low),0,1),nan=0)
        alpha=(np.all(np.isfinite(channels),axis=0)*255).astype("uint8")
        rgba=np.dstack([(rgb.transpose(1,2,0)*255).astype("uint8"),alpha])
        world="\n".join(map(str,[t.a,t.d,t.b,t.e,t.c+(t.a+t.b)/2,t.f+(t.d+t.e)/2]))+"\n"
        return tif,png_rgba(rgba),world,src.crs.to_wkt(),{"sampled_aoi_ha":float(inside.sum()*ha),"pixel_ha":ha,"statistics":stats,"crs":str(src.crs),"shape":[src.height,src.width]}

def bundle(ee,raw,layers):
    aoi,bounds=polygon(raw)
    if not isinstance(layers,list) or not 1<=len(layers)<=10:raise ValueError("Select 1–10 layers")
    report={"aoi":aoi,"created_at":datetime.now(timezone.utc).isoformat(),"area_method":"projected pixel centres, approximate","layers":[]}
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for i,l in enumerate(layers,1):
            metadata=describe(l["metadata_url"])
            if metadata["id"]!=l["dataset"]:raise ValueError("Catalog ID mismatch")
            tif=export(ee,l["dataset"],l["image_id"],bounds,l["bands"],l["scale"])
            t,p,w,crs,s=clip_tiff(tif,aoi,l["display_min"],l["display_max"])
            prefix=f"layer-{i}"
            for name,content in [(prefix+".tif",t),(prefix+".png",p),(prefix+".pgw",w),(prefix+".prj",crs)]:z.writestr(name,content)
            report["layers"].append({"request":l,"catalog":metadata,"results":s,"tiff_sha256":sha256(t).hexdigest(),"prefix":prefix})
        z.writestr("report.json",json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    return buf.getvalue(),report
