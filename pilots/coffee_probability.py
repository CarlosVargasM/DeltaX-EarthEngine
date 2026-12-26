"""Mean coffee probability (Forest Data Partnership 2026a) over MRV candidate parcels.

Numeric output only. No threshold is applied, so no coffee area is classified: MRV declares
that no threshold is approved (VP-20). The geometry is a set of FTW candidate fields, not
the boundary of the cooperative, and every record says so.
"""
import argparse
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ASSET = "projects/forestdatapartnership/assets/coffee/model_2026a"
SOURCE = "https://developers.google.com/earth-engine/datasets/catalog/projects_forestdatapartnership_assets_coffee_model_2026a"
ATTRIBUTION = "Produced by Google for the Forest Data Partnership"
YEARS = (2018, 2020, 2022, 2024)
SCOPE = "ftw_candidate_parcels_not_cooperative_boundary"


def catalogue(ee, region):
    """Number of images and native projections available per year (not evaluated)."""
    out = {}
    for year in YEARS:
        c = _collection(ee, region, year)
        crs = c.map(lambda i: i.set("crs_code", i.select("probability").projection().crs()))
        out[str(year)] = ee.Dictionary({"images": c.size(), "crs": crs.aggregate_array("crs_code").distinct()})
    return ee.Dictionary(out)


def statistics(ee, region):
    """Area sums per year on the native 10 m grid of the model (not evaluated)."""
    out = {}
    for year in YEARS:
        c = _collection(ee, region, year).select("probability")
        p = c.mosaic()
        area = ee.Image.pixelArea()
        bands = (area.rename("total_m2")
                 .addBands(area.updateMask(p.mask()).rename("observed_m2"))
                 .addBands(area.multiply(p).rename("weighted_m2")))
        out[str(year)] = bands.reduceRegion(
            reducer=ee.Reducer.sum(), geometry=region,
            crs=ee.Image(c.first()).projection(), scale=10, maxPixels=10**10)
    return ee.Dictionary(out)


def _collection(ee, region, year):
    start = ee.Date.fromYMD(year, 1, 1)
    return ee.ImageCollection(ASSET).filterDate(start, start.advance(1, "year")).filterBounds(region)


def records(territory, stats, geometry_record):
    """Turn evaluated sums into published records; stop on anything inconsistent."""
    out = []
    for year in YEARS:
        s = stats[str(year)]
        total, observed, weighted = (s.get(k) for k in ("total_m2", "observed_m2", "weighted_m2"))
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (total, observed, weighted)):
            raise RuntimeError(f"No data for {territory} {year}: {s}")
        if not 0 < observed <= total * 1.000001:
            raise RuntimeError(f"Inconsistent area for {territory} {year}: {s}")
        mean = weighted / observed
        if not 0 <= mean <= 1:
            raise RuntimeError(f"Probability outside 0-1 for {territory} {year}: {mean}")
        out.append({
            "country": territory[:2], "id": territory, "year": year,
            "observed_ha": round(observed / 10000, 4),
            "coverage_pct": round(min(100.0, 100 * observed / total), 3),
            "probability_mean": round(mean, 6),
            "classified_ha": None, "threshold": None,
            "geometry_scope": SCOPE,
            "geometry_sha256": geometry_record["sha256"],
            "parcel_count": geometry_record["parcel_count"],
        })
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--territory", default="SV-05")
    a.add_argument("--master-dir", default="mrv/engine")
    a.add_argument("--master-commit", required=True)
    a.add_argument("--run-url", required=True)
    a.add_argument("--out", required=True)
    a = a.parse_args()
    from shapely.geometry import mapping
    from engine.query import initialize
    from territorial_date_download import territories
    geometry = territories("SV", a.master_dir)[a.territory]
    record = json.loads((Path(a.master_dir) / "DeltaX-Master-Geometries.json").read_text())["cooperatives"][a.territory]
    ee = initialize(os.environ.get("GEE_PROJECT_ID"))
    region = ee.Geometry(mapping(geometry), "EPSG:4326", False)
    available = catalogue(ee, region).getInfo()
    print("AVAILABLE", json.dumps(available), flush=True)
    missing = [y for y in YEARS if not available[str(y)]["images"]]
    if missing:
        raise SystemExit(f"No images for {missing}")
    stats = statistics(ee, region).getInfo()
    print("STATISTICS", json.dumps(stats), flush=True)
    data = {
        "attribution": ATTRIBUTION, "source": SOURCE, "model": "2026a", "license": "CC BY 4.0",
        "asset": ASSET, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_url": a.run_url, "resolution_m": 10,
        "method": "Area-weighted mean of the annual probability on the native grid; no threshold applied.",
        "geometry_source": f"https://github.com/CarlosVargasM/DeltaX-MRV/blob/{a.master_commit}/engine/DeltaX-Master-Geometries.json",
        "scope_note": "FTW 2e candidate parcels; not the boundary of the cooperative.",
        "available": available,
        "records": records(a.territory, stats, record),
    }
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(data["records"], indent=1))


if __name__ == "__main__":
    main()
