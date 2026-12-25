"""Generic descriptive statistics of raw image bands; not MRV indicators."""
import math
from engine.query import validate

def summarize(ee, dataset, image_id, bounds, bands, scale):
    validate(dataset,bounds,"2026-01-01","2026-01-01")
    if not image_id or not image_id.startswith(dataset+"/"):
        raise ValueError("Select a scene from the public collection")
    if not isinstance(bands,(list,tuple)) or not bands or len(set(bands))!=len(bands):
        raise ValueError("Select distinct bands")
    if not math.isfinite(scale) or scale<=0:
        raise ValueError("Scale must be positive")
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
        # Partition in the same projected pixel grid used by reduceRegion.
        # Pixel-centre membership in half-open index ranges prevents duplicates.
        target=projection.atScale(scale)
        coords=ee.Image.pixelCoordinates(target)
        ranges=coords.reduceRegion(reducer=ee.Reducer.minMax(),geometry=region,
            crs=target,bestEffort=False,maxPixels=10**13,tileScale=4).getInfo()
        if ranges.get("x_min") is None:
            values={}
        else:
            x0,x1=int(ranges["x_min"]),int(ranges["x_max"])
            y0,y1=int(ranges["y_min"]),int(ranges["y_max"])
            count=0
            weighted=0.0
            low=high=None
            for y in range(y0,y1+1,1000):
                for x in range(x0,x1+1,1000):
                    mask=coords.select("x").gte(x).And(coords.select("x").lt(x+1000)).And(coords.select("y").gte(y)).And(coords.select("y").lt(y+1000))
                    part=selected.updateMask(mask).reduceRegion(reducer=reducer,geometry=region,
                        crs=target,bestEffort=False,maxPixels=10**13,tileScale=4).getInfo()
                    n=part.get(band+"_count") or 0
                    if n:
                        count+=n
                        weighted+=part[band+"_mean"]*n
                        low=part[band+"_min"] if low is None else min(low,part[band+"_min"])
                        high=part[band+"_max"] if high is None else max(high,part[band+"_max"])
            values={band+"_count":count,band+"_mean":weighted/count if count else None,band+"_min":low,band+"_max":high}
        rows.append({"band":band,"min":values.get(band+"_min"),"max":values.get(band+"_max"),
                     "mean":values.get(band+"_mean"),"count":values.get(band+"_count",0)})
    return {"dataset":dataset,"image":image_id,"bounds_wgs84":list(bounds),"scale_m":scale,
            "statistics":rows,"note":"Raw stored band values; native masks only. No calibration, cloud screening, environmental indicators or carbon calculations. Negative raw measurements may be valid; this is not an indicator calculation."}
