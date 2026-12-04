"""Generic descriptive statistics of raw image bands; not MRV indicators."""
import math
from engine.query import validate

def summarize(ee, dataset, image_id, bounds, bands, scale):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Select a scene from the public collection")
    if not isinstance(bands,(list,tuple)) or not 1<=len(bands)<=10 or len(set(bands))!=len(bands):
        raise ValueError("Select 1 to 10 distinct bands")
    if not math.isfinite(scale) or not 1<=scale<=100000:
        raise ValueError("Scale must be between 1 and 100000 meters")
    image=ee.Image(image_id)
    if any(b not in image.bandNames().getInfo() for b in bands):
        raise ValueError("Band unavailable")
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    reducer=ee.Reducer.mean().unweighted()
    for other in (ee.Reducer.minMax(),ee.Reducer.count()):
        reducer=reducer.combine(reducer2=other,sharedInputs=True)
    rows=[]
    # Process individually so each band retains its native projection.
    for band in bands:
        selected=image.select([band])
        projection=selected.projection()
        values=selected.reduceRegion(reducer=reducer,geometry=region,scale=scale,
            crs=projection,bestEffort=False,maxPixels=1000000,tileScale=2).getInfo()
        rows.append({"band":band,"min":values.get(band+"_min"),"max":values.get(band+"_max"),
                     "mean":values.get(band+"_mean"),"count":values.get(band+"_count",0)})
    return {"dataset":dataset,"image":image_id,"bounds_wgs84":list(bounds),"scale_m":scale,
            "statistics":rows,"note":"Raw stored band values; native masks only. No calibration, cloud screening, environmental indicators or carbon calculations. Negative raw measurements may be valid; this is not an indicator calculation."}
