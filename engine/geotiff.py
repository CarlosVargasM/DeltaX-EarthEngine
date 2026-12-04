"""Bounded GeoTIFF downloads via authenticated computePixels."""
import math
from engine.query import validate
from engine.pixel_grid import metric_grid

def options(dataset,image_id,bounds,bands,scale):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Image must belong to selected collection")
    if not 1<=len(bands)<=8 or len(set(bands))!=len(bands) or any(not isinstance(b,str) or not b for b in bands):
        raise ValueError("Select 1–8 distinct bands")
    if not math.isfinite(scale) or not 1<=scale<=100000:
        raise ValueError("Invalid scale")
    return {"fileFormat":"GEO_TIFF","grid":metric_grid(bounds,scale,len(bands))}

def export(ee,dataset,image_id,bounds,bands,scale):
    params=options(dataset,image_id,bounds,bands,scale)
    image=ee.Image(image_id)
    if any(b not in image.bandNames().getInfo() for b in bands):
        raise ValueError("Band unavailable")
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    params["expression"]=image.select(list(bands)).clip(region)
    result=ee.data.computePixels(params)
    if not isinstance(result,bytes) or len(result)>32*1024*1024 or result[:4] not in (b"II*\x00",b"MM\x00*"):
        raise ValueError("Invalid TIFF response")
    from rasterio.io import MemoryFile
    with MemoryFile(result) as mem,mem.open() as ds:
        if not ds.crs or ds.count!=len(bands) or ds.width<1 or ds.height<1:
            raise ValueError("Missing georeferencing or unexpected raster dimensions")
    return result
