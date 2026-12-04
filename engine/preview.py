"""Render bounded PNG previews with authenticated computePixels."""
import math
from engine.query import validate
from engine.pixel_grid import preview_grid

def parameters(bounds,bands,low,high,dimensions=768):
    validate("PUBLIC/IMAGE",bounds,"2026-01-01","2026-01-01")
    if len(bands) not in (1,3) or any(not isinstance(b,str) or not b for b in bands):
        raise ValueError("Select one or three bands")
    if not math.isfinite(low) or not math.isfinite(high) or low>=high:
        raise ValueError("Invalid display range")
    if not isinstance(dimensions,int) or not 64<=dimensions<=1024:
        raise ValueError("Invalid preview dimension")
    return {"bands":list(bands),"min":low,"max":high}

def render(ee,dataset,image_id,bounds,bands,low,high,dimensions=768):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Image must belong to selected public collection")
    params=parameters(bounds,bands,low,high,dimensions)
    image=ee.Image(image_id)
    if any(b not in image.bandNames().getInfo() for b in bands):
        raise ValueError("Band unavailable")
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    result=ee.data.computePixels({"expression":image.clip(region).visualize(**params),"fileFormat":"PNG","grid":preview_grid(bounds,dimensions)})
    if not isinstance(result,bytes) or len(result)>8*1024*1024 or not result.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG response")
    return result
