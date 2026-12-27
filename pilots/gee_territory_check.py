"""Independent Google Earth Engine check of the territorial stock, for any territory of the master.

The scenes are selected again in the Earth Engine catalogue, with the same model and rules, and the
totals are compared with engine/territorial_stock.py, which reads the public Sentinel-2 archive.
Optionally, a Random Forest trained around each cluster describes its cover. Nothing here replaces
the published result.
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
if __package__:
    from .gee_quota import daily_quota_rejected, tag_check
else:
    from gee_quota import daily_quota_rejected, tag_check

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from territorial_stock import MODEL, clusters, estimate, load_territories, month_window, previous_month, support

COLLECTION = "COPERNICUS/S2_SR_HARMONIZED"
SCALE = 0.0001


def grid(window, scale=10):
    west, south, east, north = window["bounds"]
    west, north = math.floor(west / scale) * scale, math.ceil(north / scale) * scale
    return {"crsCode": f"EPSG:{window['epsg']}",
            "dimensions": {"width": math.ceil((east - west) / scale), "height": math.ceil((north - south) / scale)},
            "affineTransform": {"scaleX": scale, "shearX": 0, "translateX": west, "shearY": 0, "scaleY": -scale, "translateY": north}}


def connect():
    import ee
    import google.auth
    from google.auth.transport.requests import Request
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine",
                                                 "https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(Request())
    ee.Initialize(credentials=credentials, project=os.environ["GEE_PROJECT_ID"])
    return ee


def pixels(ee, image, window):
    from rasterio.io import MemoryFile
    raw = image.select(["B4", "B8", "SCL"]).toInt32().unmask(-9999, sameFootprint=False)
    blob = ee.data.computePixels({"expression": raw, "fileFormat": "GEO_TIFF", "grid": grid(window)})
    with MemoryFile(blob) as memory, memory.open() as raster:
        red, nir, scl = raster.read().astype(float)
    if red.shape != window["hectares"].shape:
        raise ValueError("Unexpected Earth Engine grid")
    return np.where(red == -9999, np.nan, red * SCALE), np.where(nir == -9999, np.nan, nir * SCALE), scl


def cluster_month(ee, geometry, window, month, today, territory=None):
    from shapely.geometry import mapping
    start, end, partial = month_window(month, today)
    if territory:
        tag_check(ee, territory, "catalog")
    region = ee.Geometry(mapping(geometry), proj="EPSG:4326", geodesic=False)
    found = (ee.ImageCollection(COLLECTION).filterBounds(region)
             .filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat()).sort("system:time_start", False))
    # Preserve the same sorted collections and values in a single server request.
    catalog = ee.Dictionary({"ids": found.aggregate_array("system:index"),
                             "stamps": found.aggregate_array("system:time_start")}).getInfo()
    listed, stamps = catalog["ids"], catalog["stamps"]
    if len(listed) != len(stamps) or len(set(listed)) != len(listed):
        raise ValueError("Incomplete or nonunique scene catalogue")
    row = {"month": month, "partial": partial, "status": "no_data", "scenes": len(listed), "errors": []}
    if territory and listed:
        tag_check(ee, territory, "pixels")
    for index, stamp in zip(listed, stamps):
        try:
            outcome = estimate(*pixels(ee, ee.Image(f"{COLLECTION}/{index}"), window), window["hectares"])
        except Exception as error:
            if daily_quota_rejected(error):
                raise
            row["errors"].append(f"{index}: {type(error).__name__}")
            continue
        ok = np.isfinite(outcome["biomass_t"])
        if outcome["coverage"] < MODEL["min_coverage"] or not ok.any():
            continue
        row.update(status="calculated", scene_id=index, date=datetime.fromtimestamp(stamp / 1000, timezone.utc).date().isoformat(),
                   area_valid_ha=float(window["hectares"][ok].sum()), biomass_t=float(outcome["biomass_t"][ok].sum()))
        break
    if row["status"] != "calculated" and row["errors"]:
        row["status"] = "processing_error"
    return row


def compare(rows, published):
    """Difference against the published month. Different scenes or cover are shown, not hidden."""
    result = []
    for month in sorted({r["month"] for r in rows}):
        done = [r for r in rows if r["month"] == month and r["status"] == "calculated"]
        area, biomass = math.fsum(r["area_valid_ha"] for r in done), math.fsum(r["biomass_t"] for r in done)
        other = next((m for m in published["months"] if m["month"] == month), None) if published else None
        entry = {"month": month, "clusters_calculated": len(done), "area_valid_ha": round(area, 4),
                 "biomass_t": round(biomass, 3) if done else None, "biomass_t_ha": round(biomass / area, 4) if done else None,
                 "published_biomass_t_ha": other["biomass_t_ha"] if other else None, "difference_pct": None}
        if done and other and other["biomass_t_ha"]:
            entry["difference_pct"] = round(100 * (entry["biomass_t_ha"] / other["biomass_t_ha"] - 1), 3)
        result.append(entry)
    return result


def default_months(today):
    """The last complete month and the same month one year earlier."""
    last = previous_month(today.strftime("%Y-%m"))
    return [f"{int(last[:4]) - 1}{last[4:]}", last]


def months_of(entry):
    return [c["month"] for c in entry["comparison"]]


def missing(path, territories, months):
    """Territories without a comparison of these months, with the current geometry, in the published file."""
    done = json.loads(Path(path).read_text(encoding="utf-8"))["territories"] if Path(path).exists() else {}
    return [t for t in sorted(territories) if t not in done or done[t]["geometry_sha256"] != territories[t]["geometry_sha256"]
            or months_of(done[t]) != sorted(months)]


def merge(folder, out, keep=None):
    """One publishable file with the comparison of every territory checked. keep: published file whose
    territories are preserved when they were not checked again and cover the same months."""
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(folder).rglob("*.json"))]
    reports = sorted((r for r in reports if "comparison" in r), key=lambda r: r["territory"])
    if not reports:
        raise SystemExit("No comparison to publish")
    result = {"schema": "deltax.gee-territory-check/1", "source": COLLECTION, "model": MODEL,
              "checked_at": datetime.now(timezone.utc).date().isoformat(),
              "territories": {r["territory"]: {"geometry_sha256": r["geometry_sha256"], "clusters": len({c["cluster"] for c in r["clusters"]}),
                                               "comparison": r["comparison"]} for r in reports}}
    if keep and Path(keep).exists():
        months = months_of(reports[0])
        old = json.loads(Path(keep).read_text(encoding="utf-8"))["territories"]
        result["territories"] = dict(sorted({**{t: e for t, e in old.items() if months_of(e) == months}, **result["territories"]}.items()))
    Path(out).write_text(json.dumps(result, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--territory", help="Identifier of the master")
    parser.add_argument("--months", nargs="+", help="YYYY-MM; by default the last complete month and the same one a year earlier")
    parser.add_argument("--list", action="store_true", help="Print the identifiers of the master as JSON")
    parser.add_argument("--missing", help="With --list, only those without a current comparison in this published file")
    parser.add_argument("--keep", help="With --merge, published file whose other territories are preserved")
    parser.add_argument("--merge", help="Folder with reports to join into the file --out")
    parser.add_argument("--master-dir")
    parser.add_argument("--published", default=str(Path(__file__).resolve().parents[1] / "site/territorial-stock"))
    parser.add_argument("--random-forest", action="store_true")
    parser.add_argument("--out", default="gee-territory-check")
    args = parser.parse_args()
    if args.merge:
        found = merge(args.merge, args.out, args.keep)["territories"]
        rows = [c for t in found.values() for c in t["comparison"] if c["difference_pct"] is not None]
        print(f"{len(found)} territories, {len(rows)} comparisons, largest difference {max((abs(c['difference_pct']) for c in rows), default=0)} %")
        return
    territories, source = load_territories(args.master_dir)
    if args.list:
        months = args.months or default_months(datetime.now(timezone.utc).date())
        print(json.dumps(missing(args.missing, territories, months) if args.missing else sorted(territories)))
        return
    if args.territory not in territories:
        parser.error("Not in the master: " + args.territory)
    territory = territories[args.territory]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ee, today, rows = connect(), datetime.now(timezone.utc).date(), []
    args.months = args.months or default_months(today)
    quota_exhausted = False
    for name, geometry in clusters(territory["polygons"]):
        window = support(geometry, 32600 + int((geometry.centroid.x + 180) // 6) + 1)
        months = []
        for m in args.months:
            try:
                result = cluster_month(ee, geometry, window, m, today, args.territory)
            except Exception as exc:
                if not daily_quota_rejected(exc):
                    raise
                result = {"month": m, "status": "quota_exhausted", "errors": ["daily_eecu_usage_time"]}
                quota_exhausted = True
            months.append({"cluster": name, **result})
            if quota_exhausted:
                break
        rows += months
        print(json.dumps(months), flush=True)
        if quota_exhausted:
            break
        if args.random_forest:
            from shapely.geometry import mapping
            from random_forest_parallel import run as random_forest
            tag_check(ee, args.territory, "random-forest")
            rf = random_forest(ee.Geometry(mapping(geometry), proj="EPSG:4326", geodesic=False), mapping(geometry),
                               {"months": months}, lambda _, scale, w=window: grid(w, scale), out / f"random-forest-{name}")
            if rf and rf.get("quota_exhausted"):
                quota_exhausted = True
                break
    path = Path(args.published, args.territory + ".json")
    published = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if published and published["territory"]["geometry_sha256"] != territory["geometry_sha256"]:
        published = None  # The published series belongs to another version of the geometry.
    report = {"territory": args.territory, "geometry_sha256": territory["geometry_sha256"], "master": source, "model": MODEL,
              "source": COLLECTION, "comparison": compare(rows, published), "clusters": rows,
              "quota_exhausted": quota_exhausted, "requested_months": args.months}
    (out / f"{args.territory}.json").write_text(json.dumps(report, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    print("COMPARISON", json.dumps(report["comparison"]), flush=True)
    if quota_exhausted:
        raise SystemExit("Daily EECU quota exhausted; partial report preserved; no application retry")
    if any(r["status"] == "processing_error" for r in rows):
        raise SystemExit("Some clusters could not be processed")


if __name__ == "__main__":
    main()

