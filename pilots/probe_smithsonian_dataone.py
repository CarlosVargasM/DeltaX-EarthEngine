"""Discover official DataONE public file identifiers; no data download."""
import json,requests
from pathlib import Path
names=["PAN_2023_660000_994500.laz","PAN_2023_659500_994000.laz","PAN_2023_659500_994500.laz","PAN_2023_660000_994000.laz","PNM_2023_05_26_chm.tif","PNM_2023_05_26_dsm.tif","PNM_2023_05_26_dtm.tif"]
out={}
for name in names:
    try:
        r=requests.get("https://cn.dataone.org/cn/v2/query/solr",params={"q":'fileName:"'+name+'"',"fl":"id,fileName,formatId,size,readPermission,replicaMN,resourceMap","rows":100,"wt":"json"},timeout=30)
        r.raise_for_status();out[name]=r.json()["response"]
    except Exception as e:out[name]={"error":str(e)[:300]}
try:
    r=requests.get("https://api.datacite.org/dois/10.60635/C3F593",timeout=30);r.raise_for_status();d=r.json()["data"]["attributes"];out["doi"]={k:d.get(k) for k in ("url","titles","relatedIdentifiers","rightsList")}
except Exception as e:out["doi"]={"error":str(e)[:300]}
Path("smithsonian-dataone-probe.json").write_text(json.dumps(out,indent=2))
print("DATAONE_PROBE",json.dumps(out),flush=True)
