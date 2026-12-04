"""Bounded georeferenced image download from Earth Engine."""
import math
from urllib.parse import urlsplit
from urllib.request import urlopen
from engine.query import validate

MAX_BYTES=32*1024*1024

def options(dataset,image_id,bounds,bands,scale):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Image must belong to selected collection")
    if not 1<=len(bands)<=8 or len(set(bands))!=len(bands) or any(not isinstance(b,str) or not b for b in bands):
        raise ValueError("Select 1–8 distinct bands")
    if not math.isfinite(scale) or not 1<=scale<=100000:
        raise ValueError("Invalid scale in meters")
    w,s,e,n=bounds
    # Conservative preliminary estimate in EPSG:4326; server enforces actual limits.
    width=math.ceil((e-w)*111320/scale)+2
    height=math.ceil((n-s)*111320/scale)+2
    if width>10000 or height>10000 or width*height*len(bands)*8>24*1024*1024:
        raise ValueError("Reduce region or bands, or increase scale; export exceeds preliminary limit")
    return {"bands":list(bands),"scale":scale,"crs":"EPSG:4326","format":"GEO_TIFF","filePerBand":False}

def fetch_tiff(url):
    p=urlsplit(url)
    if p.scheme!="https" or p.hostname!="earthengine.googleapis.com":
        raise ValueError("Unexpected download host")
    with urlopen(url,timeout=90) as response:
        final=urlsplit(response.geturl())
        if final.scheme!="https" or final.hostname!="earthengine.googleapis.com":
            raise ValueError("Unexpected redirect")
        data=response.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES or data[:4] not in (b"II*\x00",b"MM\x00*"):
        raise ValueError("Invalid or oversized TIFF")
    return data

def export(ee,dataset,image_id,bounds,bands,scale,download=fetch_tiff):
    params=options(dataset,image_id,bounds,bands,scale)
    image=ee.Image(image_id)
    actual=image.bandNames().getInfo()
    if any(b not in actual for b in bands):
        raise ValueError("Band unavailable")
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    params["region"]=region
    return download(image.select(list(bands)).clip(region).getDownloadURL(params))
