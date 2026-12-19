"""Source contract for soil/ecology. Keep raw native-grid observations in existing SQL."""
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import urlopen, Request
import json, math, sqlite3

DEPTHS = (0, 10, 30, 60, 100, 200)
P = "OpenLandMap/SOL/"
# Native encoding -> physical unit. pH raw deci-pH; SOC raw 5 g/kg; bulk raw 10 kg/m³.
SOURCES = {
    "olm_sand": (P+"SOL_SAND-WFRACTION_USDA-3A1A1A_M/v02", "%", 1, False),
    "olm_clay": (P+"SOL_CLAY-WFRACTION_USDA-3A1A1A_M/v02", "%", 1, False),
    "olm_ph": (P+"SOL_PH-H2O_USDA-4C1A2A_M/v02", "pH", .1, False),
    "olm_soc": (P+"SOL_ORGANIC-CARBON_USDA-6A1C_M/v02", "g/kg", 5, False),
    "olm_density": (P+"SOL_BULKDENS-FINEEARTH_USDA-4A1H_M/v02", "kg/m³", 10, False),
    "olm_fc": (P+"SOL_WATERCONTENT-33KPA_USDA-4B1C_M/v01", "vol %", 1, False),
    "olm_texture": (P+"SOL_TEXTURE-CLASS_USDA-TT_M/v02", "USDA class", 1, True),
    "olm_taxonomy": (P+"SOL_GRTGROUP_USDA-SOILTAX_C/v01", "USDA great group", 1, True),
}
ECO = "RESOLVE/ECOREGIONS/2017"
PROFILE_API = "https://dsiweb.cse.msu.edu/soil-query-api/soil"
ECO_FIELDS = ["ECO_ID","ECO_NAME","BIOME_NUM","BIOME_NAME","REALM","NNH","NNH_NAME"]
TEXTURE = {1:"Cl",2:"SiCl",3:"SaCl",4:"ClLo",5:"SiClLo",6:"SaClLo",7:"Lo",8:"SiLo",9:"SaLo",10:"Si",11:"LoSa",12:"Sa"}

def profile_url(lat, lon, fmt="json"):
    if not all(map(math.isfinite,(lat,lon))) or not (-90<=lat<=90 and -180<=lon<=180) or fmt not in ("json","sol"):
        raise ValueError("Invalid coordinates or format")
    return PROFILE_API+"?"+urlencode({"lat":lat,"lon":lon,"format":fmt})

def profile(lat,lon):
    """Fetch original nearest gridded profile, not a measured soil pit."""
    with urlopen(Request(profile_url(lat,lon),headers={"Accept":"application/json","User-Agent":"DeltaX-EarthEngine/1.0"}),timeout=30) as response:
        raw=json.load(response)
    if not isinstance(raw.get("profile"),dict) or not isinstance(raw.get("distance_km"),(int,float)) or not math.isfinite(raw["distance_km"]) or raw["distance_km"]<0:
        raise ValueError("Invalid provider response")
    return raw

def summarize(db, tid, source, band):
    _,unit,factor,categorical=SOURCES[source]
    sql="SELECT value FROM observation WHERE territory=? AND source=? AND band=? AND valid=1 AND value IS NOT NULL"
    values=[v[0] for v in db.execute(sql,(tid,source,band)) if not (source=="olm_taxonomy" and v[0]==0)]
    result={"unit":unit,"valid_cells":len(values),"aggregation":"intersecting native cells; unweighted"}
    if not values: return {**result,"status":"no_data"}
    if categorical:
        from collections import Counter
        counts=Counter(int(v) for v in values)
        return {**result,"status":"ok","class_counts":dict(sorted(counts.items())),"mode":min(counts,key=lambda k:(-counts[k],k))}
    values=[v*factor for v in values]
    return {**result,"status":"ok","mean":sum(values)/len(values),"min":min(values),"max":max(values)}

def ecoregions(ee, geom):
    # Polygon-level intersections, including partial coverage, no centroid-only classification.
    aoi=ee.Geometry(geom)
    total=aoi.area(1)
    def intersect(f):
        cut=f.geometry().intersection(aoi,1)
        return ee.Feature(None,f.toDictionary(ECO_FIELDS)).set("intersection_ha",cut.area(1).divide(10000))
    rows=ee.FeatureCollection(ECO).filterBounds(aoi).map(intersect).getInfo()["features"]
    grouped={}
    for row in rows:
        p=row["properties"]
        if p["intersection_ha"]<=0:continue
        key=p["ECO_ID"]
        if key not in grouped:grouped[key]=p.copy()
        else:grouped[key]["intersection_ha"]+=p["intersection_ha"]
    area=float(total.getInfo())/10000
    for p in grouped.values():p["territory_pct"]=100*p["intersection_ha"]/area if area else None
    return sorted(grouped.values(),key=lambda p:-p["intersection_ha"])
