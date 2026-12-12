import os,io,zipfile,json
from engine.query import initialize,search
from engine.territorial_bundle import bundle
from engine.catalog import ROOT
ee=initialize(os.environ.get("GEE_PROJECT_ID"))
# Public exploratory point only, no producer coordinates.
aoi={"type":"Polygon","coordinates":[[[-80.43,7.96],[-80.425,7.96],[-80.425,7.965],[-80.43,7.965],[-80.43,7.96]]]}
dataset="COPERNICUS/S2_SR_HARMONIZED"
rows=search(ee,dataset,[-80.43,7.96,-80.425,7.965],"2025-01-01","2025-01-31",20)["observations"]
if len(rows)<2:raise RuntimeError("Need two scenes")
layers=[{"dataset":dataset,"image_id":r["id"],"metadata_url":ROOT.replace("catalog.json","COPERNICUS/COPERNICUS_S2_SR_HARMONIZED.json"),"bands":["B4","B3","B2"],"scale":10,"display_min":0,"display_max":3000} for r in rows[:2]]
data,report=bundle(ee,aoi,layers)
with zipfile.ZipFile(io.BytesIO(data)) as z:
    assert z.testzip() is None
    assert len(z.namelist())==9
assert all(x["results"]["statistics"][0]["valid_count"]>0 for x in report["layers"])
with open("territorial-live.zip","wb") as f:f.write(data)
print(json.dumps(report,indent=2,ensure_ascii=False))
