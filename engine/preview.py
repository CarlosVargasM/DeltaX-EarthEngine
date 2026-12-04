"""Render a bounded PNG preview using actual Earth Engine image data."""
import math
from urllib.request import urlopen
from urllib.parse import urlsplit
from engine.query import validate

def parameters(bounds, bands, low, high, dimensions=768):
    validate("PUBLIC/IMAGE", bounds, "2026-01-01", "2026-01-01")
    if len(bands) not in (1,3) or any(not isinstance(b,str) or not b for b in bands):
        raise ValueError("Select one or three bands")
    if not math.isfinite(low) or not math.isfinite(high) or low>=high:
        raise ValueError("Invalid display range")
    if not isinstance(dimensions,int) or not 64<=dimensions<=1024:
        raise ValueError("Preview dimension must be 64–1024")
    return {"bands":list(bands),"min":low,"max":high,"dimensions":dimensions,"format":"png"}

def fetch_png(url):
    p=urlsplit(url)
    if p.scheme!="https" or p.hostname!="earthengine.googleapis.com":
        raise ValueError("Unexpected thumbnail host")
    with urlopen(url,timeout=60) as response:
        if urlsplit(response.geturl()).hostname!="earthengine.googleapis.com":
            raise ValueError("Unexpected redirect")
        data=response.read(8*1024*1024+1)
    if len(data)>8*1024*1024 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG response")
    return data

def render(ee, dataset, image_id, bounds, bands, low, high, dimensions=768, download=fetch_png):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Image must belong to selected public collection")
    params=parameters(bounds,bands,low,high,dimensions)
    image=ee.Image(image_id)
    actual=image.bandNames().getInfo()
    if any(b not in actual for b in bands):
        raise ValueError("Selected band not available")
    params["region"]=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    return download(image.getThumbURL(params))
