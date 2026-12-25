"""Bounded GeoTIFF downloads via authenticated computePixels."""
import math
from engine.query import validate
from engine.pixel_grid import metric_grid

def options(dataset,image_id,bounds,bands,scale):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Image must belong to selected collection")
    if not bands or len(set(bands))!=len(bands) or any(not isinstance(b,str) or not b for b in bands):
        raise ValueError("Select distinct bands")
    if not math.isfinite(scale) or scale<=0:
        raise ValueError("Invalid scale")
    return {"fileFormat":"GEO_TIFF","grid":metric_grid(bounds,scale,len(bands))}

def export(ee,dataset,image_id,bounds,bands,scale):
    params=options(dataset,image_id,bounds,bands,scale)
    image=ee.Image(image_id)
    if any(b not in image.bandNames().getInfo() for b in bands):
        raise ValueError("Band unavailable")
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    params["expression"]=image.select(list(bands)).clip(region)
    from rasterio.io import MemoryFile
    from rasterio.windows import Window
    from rasterio.transform import Affine
    grid=params["grid"]
    width,height=(grid["dimensions"][k] for k in ("width","height"))
    a=grid["affineTransform"]
    transform=Affine(a["scaleX"],0,a["translateX"],0,a["scaleY"],a["translateY"])
    # Bound individual requests, not the output extent or resolution.
    edge=max(1,min(10000,math.isqrt((24*1024*1024)//(8*len(bands)))))
    with MemoryFile() as out:
        with out.open(driver="GTiff",width=width,height=height,count=len(bands),dtype="float64",crs=grid["crsCode"],transform=transform,nodata=float("nan"),BIGTIFF="IF_SAFER",compress="deflate") as dst:
            for y in range(0,height,edge):
                for x in range(0,width,edge):
                    w,h=min(edge,width-x),min(edge,height-y)
                    tile={**grid,"dimensions":{"width":w,"height":h},"affineTransform":{**a,"translateX":a["translateX"]+x*a["scaleX"],"translateY":a["translateY"]+y*a["scaleY"]}}
                    result=ee.data.computePixels({**params,"grid":tile})
                    if not isinstance(result,bytes) or result[:4] not in (b"II*\\x00",b"MM\\x00*"):
                        raise ValueError("Invalid TIFF response")
                    with MemoryFile(result) as mem,mem.open() as ds:
                        if ds.count!=len(bands) or ds.width!=w or ds.height!=h or ds.crs!=dst.crs or not ds.transform.almost_equals(dst.window_transform(Window(x,y,w,h))):
                            raise ValueError("Unexpected tile grid")
                        dst.write(ds.read(masked=True).astype("float64").filled(float("nan")),window=Window(x,y,w,h))
        return out.read()
