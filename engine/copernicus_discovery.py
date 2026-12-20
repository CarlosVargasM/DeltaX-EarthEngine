"""Optional GeoBridge adapter: read-only Copernicus metadata, no imagery or downloads.
Uses upstream GeoBridge MIT v0.1.16. Keep existing EarthEngine/MRV data paths.
"""
import argparse
import json
from importlib.metadata import version

def discover(keyword, service=None, *, backend=None):
    if not isinstance(keyword,str) or not keyword.strip():raise ValueError("keyword required")
    if service is not None and service not in ("c3s","cams","cems"):raise ValueError("unsupported service")
    if backend is None:
        if version("geobridge")!="0.1.16":raise RuntimeError("GeoBridge version not validated")
        import geobridge as backend
    kwargs={"keyword":keyword.strip()}
    if service:kwargs["services"]=[service.upper()]
    found=backend.discover(**kwargs)
    rows=[{"id":d.id,"title":d.title,"service":d.service} for d in found]
    return {"status":"catalogue_only","source":"GeoBridge 0.1.16 bundled snapshot","results":rows}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keyword")
    p.add_argument("--service",choices=["c3s","cams","cems"])
    args=p.parse_args()
    print(json.dumps(discover(args.keyword,args.service),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
