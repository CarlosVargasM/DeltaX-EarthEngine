"""Bounded grids for Earth Engine computePixels."""
import math

def preview_grid(bounds, dimensions):
    w,s,e,n=bounds
    # WGS84 display grid; no assertion of metric pixel size.
    ratio=(e-w)*max(0.01,math.cos(math.radians((s+n)/2)))/(n-s)
    width=max(1,round(dimensions*min(1,ratio)))
    height=max(1,round(dimensions*min(1,1/ratio)))
    return {"dimensions":{"width":width,"height":height},
            "affineTransform":{"scaleX":(e-w)/width,"shearX":0,"translateX":w,"shearY":0,"scaleY":-(n-s)/height,"translateY":n},
            "crsCode":"EPSG:4326"}

def metric_grid(bounds, scale, band_count):
    from rasterio.warp import transform_bounds
    w,s,e,n=bounds
    if e-w>6 or n-s>6:
        raise ValueError("Export a region at most six degrees wide and high")
    mid=(s+n)/2
    if mid>=84: epsg=3413
    elif mid<=-80: epsg=3031
    else:
        zone=max(1,min(60,int(((w+e)/2+180)//6)+1))
        epsg=(32600 if mid>=0 else 32700)+zone
    crs=f"EPSG:{epsg}"
    left,bottom,right,top=transform_bounds("EPSG:4326",crs,w,s,e,n)
    left=math.floor(left/scale)*scale
    top=math.ceil(top/scale)*scale
    width=math.ceil((right-left)/scale)
    height=math.ceil((top-bottom)/scale)
    if min(width,height)<1 or max(width,height)>10000 or width*height*band_count*8>24*1024*1024:
        raise ValueError("Export exceeds local size limit")
    return {"dimensions":{"width":width,"height":height},
            "affineTransform":{"scaleX":scale,"shearX":0,"translateX":left,"shearY":0,"scaleY":-scale,"translateY":top},
            "crsCode":crs}
