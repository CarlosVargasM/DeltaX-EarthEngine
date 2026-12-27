"""Monthly biomass and stored-CO2 estimates for any territory of the DeltaX master.

The territory, its geometry and its area always come from the DeltaX-MRV masters; no
territory, coordinate or area is written here. The model and its selection rules are the
approved ones (SQL056 v2): SCL 4 and 5, non-negative NDVI, latest scene of the month with
at least 70 % valid support, non-negative model output, and changes only over the support
shared by two consecutive months. The rule is applied to each cluster of nearby parcels,
because the parcels of one territory can be spread over several Sentinel-2 tiles.

The result is an exploratory estimate of a stock. It is not a CO2 flux, a removal or a credit.
"""
import argparse
import base64
import calendar
import gzip
import hashlib
import json
import math
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import numpy as np

MASTER = "https://raw.githubusercontent.com/CarlosVargasM/DeltaX-MRV/main/engine/"
COOPERATIVES, GEOMETRIES = "DeltaX-Master-Cooperatives.json", "DeltaX-Master-Geometries.json"
STAC = "https://earth-search.aws.element84.com/v1/search"
COLLECTION = "sentinel-2-c1-l2a"
# SQL056 v2 (DeltaX-MRV, engine/sql/056_single_biomass_model.sql).
MODEL = {"code": "SQL056", "version": "2", "ndvi_offset": 0.2, "ndvi_multiplier": 80.0,
         "carbon_fraction": 0.47, "co2_per_carbon": 44 / 12, "scl_allowed": [4, 5], "min_coverage": 0.70}
CELL_DEGREES = 0.04  # Grouping of parcels to share raster reads; same cell as MRV parcel_indices.
PIXEL_M = 10


def fetch(url, body=None, waits=(3, 10, 25, 50)):
    """Read a public address. A momentary refusal of the server is tried again; any other answer is an error."""
    data = None if body is None else json.dumps(body).encode()
    request = Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": "territorial-stock/1"})
    for wait in (*waits, None):
        try:
            with urlopen(request, timeout=90) as response:
                return response.read()
        except (URLError, TimeoutError, ConnectionError) as error:
            if wait is None or isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(wait * (1 + random.random()))


def read_master(name, folder=None):
    return Path(folder, name).read_bytes() if folder else fetch(MASTER + name)


def load_territories(folder=None):
    """Every territory of the master with its verified geometry, as {id: record}."""
    from shapely.geometry import shape
    rows_raw, geometry_raw = read_master(COOPERATIVES, folder), read_master(GEOMETRIES, folder)
    rows, geometries = json.loads(rows_raw), json.loads(geometry_raw)
    result = {}
    for row in rows:
        ident = row["id"]
        if ident in result:
            raise ValueError("Duplicate territory in the master: " + ident)
        record = geometries.get("cooperatives", {}).get(ident)
        site = geometries.get("additional_sites", {}).get(ident)
        if record and not site:
            raw = gzip.decompress(base64.b64decode(record["geometry_gzip"]))
            digest = hashlib.sha256(raw).hexdigest()
            if digest != record["sha256"]:
                raise ValueError("Geometry digest mismatch: " + ident)
            if record["target_ha"] != row["reported_area_ha"]:
                raise ValueError("Area changed in the master; rebuild the geometry: " + ident)
            polygons = [shape(f["geometry"]) for f in json.loads(raw)["features"]]
            scope, area = "candidate_fields_not_legal_boundary", record["union_area_ha"]
        elif site and not record:
            digest = hashlib.sha256(json.dumps(site["geometry"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            polygons, scope, area = [shape(site["geometry"])], "monitoring_site_not_legal_boundary", site["area_ha"]
        else:
            raise ValueError("Territory without a single master geometry: " + ident)
        result[ident] = {"id": ident, "name": row["name"], "country": row["country"], "polygons": polygons,
                         "geometry_sha256": digest, "parcel_count": len(polygons), "master_area_ha": area,
                         "reported_area_ha": row["reported_area_ha"], "scope": scope}
    source = {"repository": "CarlosVargasM/DeltaX-MRV", "cooperatives_sha256": hashlib.sha256(rows_raw).hexdigest(),
              "geometries_sha256": hashlib.sha256(geometry_raw).hexdigest()}
    return result, source


def clusters(polygons, cell=CELL_DEGREES):
    """Disjoint groups of nearby parcels. A shared piece of land is counted once."""
    from shapely.ops import unary_union
    groups = {}
    for polygon in polygons:
        p = polygon.representative_point()
        groups.setdefault((math.floor(p.x / cell), math.floor(p.y / cell)), []).append(polygon)
    used, result = None, []
    for key, members in sorted(groups.items()):
        union = unary_union(members)
        rest = union if used is None else union.difference(used)
        used = union if used is None else used.union(union)
        if not rest.is_empty:
            result.append((f"{key[0]}_{key[1]}", rest))
    return result


def support(geometry, epsg):
    """Native 10 m window of a cluster and the exact hectares of the cluster in each pixel."""
    import shapely
    from pyproj import Transformer
    local = shapely.transform(geometry, Transformer.from_crs(4326, epsg, always_xy=True).transform, interleaved=False)
    west, south, east, north = local.bounds
    west, south = (math.floor(v / PIXEL_M) * PIXEL_M for v in (west, south))
    east, north = (math.ceil(v / PIXEL_M) * PIXEL_M for v in (east, north))
    # Keep the window aligned to the 20 m grid of the scene classification.
    west, south, east, north = west - west % 20, south - south % 20, east + (-east) % 20, north + (-north) % 20
    width, height = round((east - west) / PIXEL_M), round((north - south) / PIXEL_M)
    x = west + PIXEL_M * np.arange(width)
    y = north - PIXEL_M * np.arange(height)
    xx, yy = np.meshgrid(x, y)
    cells = shapely.box(xx, yy - PIXEL_M, xx + PIXEL_M, yy)
    shapely.prepare(local)
    hectares = np.zeros((height, width))
    touched = shapely.intersects(local, cells)
    hectares[touched] = shapely.area(shapely.intersection(cells[touched], local)) / 10000
    return {"epsg": epsg, "bounds": (west, south, east, north), "hectares": hectares}


def estimate(red, nir, scl, hectares, model=MODEL):
    """Apply the approved model to physical reflectances. Missing pixels stay missing."""
    inside = hectares > 0
    total = float(hectares.sum())
    observed = inside & np.isin(scl, model["scl_allowed"]) & np.isfinite(red) & np.isfinite(nir)
    observed &= (red >= 0) & (nir >= 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        observed &= (red + nir) > 0
        ndvi = np.where(observed, (nir - red) / np.where(observed, nir + red, 1), np.nan)
        valid = observed & (ndvi >= 0)
        density = (ndvi - model["ndvi_offset"]) * model["ndvi_multiplier"]
        calculated = valid & (density >= 0)
    return {"coverage": float(hectares[valid].sum()) / total if total else 0.0, "total_ha": total,
            "biomass_t": np.where(calculated, density * hectares, np.nan),
            "ndvi": np.where(calculated, ndvi, np.nan)}


def discover(bbox, start, end):
    """Every scene of the window; the catalogue is read to its last page."""
    body = {"collections": [COLLECTION], "bbox": list(bbox), "limit": 100,
            "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z"}
    url, items, visited = STAC, {}, set()
    while True:
        key = (url, json.dumps(body, sort_keys=True))
        if key in visited:
            raise ValueError("Repeated catalogue page")
        visited.add(key)
        page = json.loads(fetch(url, body))
        for item in page["features"]:
            if item["collection"] != COLLECTION:
                raise ValueError("Unexpected collection")
            items[item["id"]] = item
        link = next((x for x in page.get("links", []) if x.get("rel") == "next"), None)
        if link is None:
            return list(items.values())
        url = urljoin(url, link["href"])
        body = {**body, **link.get("body", {})}


def item_epsg(item):
    code = item["properties"].get("proj:epsg") or str(item["properties"].get("proj:code", "")).replace("EPSG:", "")
    return int(code)


def contains(item, window):
    height, width = item["assets"]["red"]["proj:shape"]
    t = item["assets"]["red"]["proj:transform"]
    west, south, east, north = window["bounds"]
    return t[2] <= west and east <= t[2] + width * t[0] and north <= t[5] and south >= t[5] + height * t[4]


class Scene:
    """Opens the bands of one scene once and reads the windows of every cluster."""

    def __init__(self, item):
        self.item, self.sources = item, {}

    def read(self, band, window):
        import rasterio
        from rasterio.windows import from_bounds
        if band not in self.sources:
            self.sources[band] = rasterio.open(self.item["assets"][band]["href"])
        source = self.sources[band]
        raw = source.read(1, window=from_bounds(*window["bounds"], transform=source.transform).round_offsets().round_lengths()).astype(float)
        if band == "scl":
            return np.repeat(np.repeat(raw, 2, axis=0), 2, axis=1)
        meta = self.item["assets"][band]["raster:bands"][0]
        return np.where(raw == meta.get("nodata", 0), np.nan, raw * meta["scale"] + meta["offset"])

    def close(self):
        for source in self.sources.values():
            source.close()


def month_window(month, today):
    year, number = map(int, month.split("-"))
    last = date(year, number, calendar.monthrange(year, number)[1])
    return date(year, number, 1), min(last, today), last > today


def months_between(first, last):
    year, number = map(int, first.split("-"))
    while f"{year}-{number:02d}" <= last:
        yield f"{year}-{number:02d}"
        year, number = (year + 1, 1) if number == 12 else (year, number + 1)


def partition(groups, items, parts=8):
    """Independent work units: clusters covered by the same tiles, with the scenes of those tiles."""
    tiles = {}
    for item in items:
        t = item["assets"]["red"]["proj:transform"]
        tiles.setdefault((item_epsg(item), t[2], t[5]), []).append(item)
    units = {}
    for key, group in groups.items():
        cover = frozenset(tile for tile, scenes in tiles.items()
                          if tile[0] in group["windows"] and contains(scenes[0], group["windows"][tile[0]]))
        if cover:
            units.setdefault(cover, []).append(key)
    result = []
    for cover, members in units.items():
        scenes = [i for tile in sorted(cover) for i in tiles[tile]]
        step = max(8, -(-len(members) // parts))
        result += [({k: groups[k] for k in members[n:n + step]}, scenes) for n in range(0, len(members), step)]
    return result


def process_month(month, groups, items, today):
    """Latest passing scene for each cluster of the month. Errors are kept apart from missing data."""
    import rasterio
    start, end, partial = month_window(month, today)
    results = {}
    options = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
               "GDAL_HTTP_TIMEOUT": "60", "GDAL_HTTP_MAX_RETRY": "4", "GDAL_HTTP_RETRY_DELAY": "2",
               "VSI_CACHE": "TRUE", "GDAL_CACHEMAX": 256}
    with rasterio.Env(**options):
        for item in sorted(items, key=lambda i: (i["properties"]["datetime"], i["id"]), reverse=True):
            epsg, scene = item_epsg(item), Scene(item)
            try:
                for key, group in groups.items():
                    if key in results and results[key]["status"] == "calculated":
                        continue
                    window = group["windows"].get(epsg)
                    if window is None or not contains(item, window):
                        continue
                    entry = results.setdefault(key, {"status": "no_data", "attempts": 0, "errors": []})
                    try:
                        entry["attempts"] += 1
                        scl = scene.read("scl", window)
                        hectares = window["hectares"]
                        possible = float(hectares[np.isin(scl, MODEL["scl_allowed"])].sum()) / float(hectares.sum())
                        if possible < MODEL["min_coverage"]:
                            continue
                        outcome = estimate(scene.read("red", window), scene.read("nir", window), scl, hectares)
                        if outcome["coverage"] < MODEL["min_coverage"] or not np.isfinite(outcome["biomass_t"]).any():
                            continue
                        entry.update(outcome, status="calculated", scene=item["id"], epsg=epsg,
                                     datetime=item["properties"]["datetime"])
                    except Exception as error:  # Reported in the output; never turned into an observation.
                        entry["errors"].append(f"{item['id']}: {type(error).__name__}")
            finally:
                scene.close()
    for entry in results.values():
        if entry["status"] != "calculated" and entry["errors"]:
            entry["status"] = "processing_error"
    return {"month": month, "partial": partial, "groups": results}


def summarize(territory, group_keys, windows, monthly):
    """Territory totals and changes over identical support of consecutive months."""
    ratio = MODEL["carbon_fraction"] * MODEL["co2_per_carbon"]
    rows, previous = [], {}
    total = math.fsum(windows[k] for k in group_keys)
    for record in monthly:
        current = {k: record["groups"][k] for k in group_keys
                   if record["groups"].get(k, {}).get("status") == "calculated"}
        failed = [k for k in group_keys if record["groups"].get(k, {}).get("status") == "processing_error"]
        row = {"month": record["month"], "partial": record["partial"], "status": "no_data", "area_ha": round(total, 4),
               "area_valid_ha": 0.0, "coverage_pct": 0.0, "clusters": len(group_keys), "clusters_calculated": len(current),
               "clusters_with_error": len(failed), "ndvi_mean": None, "biomass_t": None, "biomass_t_ha": None,
               "co2_t": None, "co2_t_ha": None, "area_common_ha": None, "delta_biomass_t": None, "delta_co2_t": None,
               "delta_co2_t_ha": None, "first_scene_utc": None, "last_scene_utc": None, "scenes": []}
        if current:
            area = biomass = weighted = 0.0
            for key, entry in current.items():
                ok = np.isfinite(entry["biomass_t"])
                hectares = entry["hectares"]
                area += float(hectares[ok].sum())
                biomass += float(entry["biomass_t"][ok].sum())
                weighted += float((entry["ndvi"][ok] * hectares[ok]).sum())
            stamps = sorted(e["datetime"] for e in current.values())
            row.update(status="calculated", area_valid_ha=round(area, 4), coverage_pct=round(100 * area / total, 3),
                       ndvi_mean=round(weighted / area, 5), biomass_t=round(biomass, 3), biomass_t_ha=round(biomass / area, 4),
                       co2_t=round(biomass * ratio, 3), co2_t_ha=round(biomass * ratio / area, 4),
                       first_scene_utc=stamps[0], last_scene_utc=stamps[-1],
                       scenes=sorted({e["scene"] for e in current.values()}))
            common = delta = 0.0
            for key in current.keys() & previous.keys():
                a, b = previous[key], current[key]
                if a["epsg"] != b["epsg"]:
                    continue
                ok = np.isfinite(a["biomass_t"]) & np.isfinite(b["biomass_t"])
                common += float(b["hectares"][ok].sum())
                delta += float((b["biomass_t"][ok] - a["biomass_t"][ok]).sum())
            if common:
                row.update(area_common_ha=round(common, 4), delta_biomass_t=round(delta, 3),
                           delta_co2_t=round(delta * ratio, 3), delta_co2_t_ha=round(delta * ratio / common, 4))
        elif failed:
            row["status"] = "processing_error"
        rows.append(row)
        previous = current
    return {"territory": {k: territory[k] for k in ("id", "name", "country", "scope", "parcel_count", "geometry_sha256",
                                                   "master_area_ha", "reported_area_ha")}, "months": rows}


def run(identifiers, first, last, master_dir=None, workers=16, today=None):
    from shapely.geometry import box
    from shapely.ops import unary_union
    today = today or datetime.now(timezone.utc).date()
    territories, source = load_territories(master_dir)
    selected = list(territories) if identifiers == ["all"] else identifiers
    unknown = [i for i in selected if i not in territories]
    if unknown:
        raise ValueError("Not in the master: " + ", ".join(unknown))
    months = [m for m in months_between(first, last) if month_window(m, today)[0] <= today]
    if not months:
        raise ValueError("Empty period")
    groups, areas, keys = {}, {}, {}
    boxes = {}
    for ident in selected:
        for name, geometry in clusters(territories[ident]["polygons"]):
            key = f"{ident}/{name}"
            zone = 32600 + int((geometry.centroid.x + 180) // 6) + 1
            groups[key] = {"windows": {zone: support(geometry, zone)}}
            areas[key] = float(groups[key]["windows"][zone]["hectares"].sum())
            keys.setdefault(ident, []).append(key)
            boxes.setdefault(territories[ident]["country"], []).append(box(*geometry.bounds))
    regions = {country: unary_union(parts).bounds for country, parts in boxes.items()}

    def catalogue(month):
        start, end, _ = month_window(month, today)
        items = {}
        for bounds in regions.values():
            items.update({i["id"]: i for i in discover(bounds, start, end)})
        return partition(groups, list(items.values()))

    # The reads wait for the network, so months and tiles advance at the same time. The result
    # does not depend on the order: each cluster belongs to one unit of each month.
    with ThreadPoolExecutor(min(workers, 6)) as pool:
        units = [(month, *unit) for month, found in zip(months, pool.map(catalogue, months)) for unit in found]
    monthly = {m: {"month": m, "partial": month_window(m, today)[2], "groups": {}} for m in months}
    with ThreadPoolExecutor(workers) as pool:
        for n, record in enumerate(pool.map(lambda unit: process_month(*unit, today), units), 1):
            for key, entry in record["groups"].items():
                if entry["status"] == "calculated":
                    entry["hectares"] = groups[key]["windows"][entry["epsg"]]["hectares"]
            monthly[record["month"]]["groups"].update(record["groups"])
            done = sum(e["status"] == "calculated" for e in record["groups"].values())
            print(json.dumps({"unit": f"{n}/{len(units)}", "month": record["month"], "clusters": len(record["groups"]), "calculated": done}), flush=True)
    monthly = list(monthly.values())
    common = {"schema": "deltax.territorial-stock/1", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "master": source, "model": MODEL, "imagery": {"collection": COLLECTION, "catalogue": STAC,
              "mission": "Copernicus Sentinel-2 L2A Collection 1", "resolution_m": PIXEL_M},
              "interpretation": "Exploratory estimate of stored stock from a linear NDVI model without local calibration. "
                                "Not a CO2 flux, a removal, a measured biomass or a credit."}
    return {ident: {**common, **summarize(territories[ident], keys[ident], areas, monthly)} for ident in selected}


def previous_month(month):
    year, number = map(int, month.split("-"))
    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"


def extend(published, calculated):
    """Published months followed by the new ones. The first calculated month is the last published one that is kept:
    it must be identical, because the change of the next month was measured against it."""
    first = calculated["months"][0]["month"]
    if any(published[k] != calculated[k] for k in ("schema", "model", "imagery", "territory")):
        raise ValueError("Different master geometry or model: calculate the complete period again")
    shared = next((m for m in published["months"] if m["month"] == first), None)
    if shared is None:
        raise ValueError("The periods do not meet")
    if published["months"][-1]["month"] > calculated["months"][-1]["month"]:
        raise ValueError("The new period must reach the last published month")
    fields = ("partial", "status", "area_valid_ha", "biomass_t", "scenes")
    if any(shared[k] != calculated["months"][0][k] for k in fields):
        raise ValueError(f"{first} changed since it was published: start from that month")
    kept = [m for m in published["months"] if m["month"] <= first]
    return {**calculated, "months": kept + calculated["months"][1:]}


def annual(months):
    """Mean of the last twelve complete months and of the same months one year before.

    The estimate follows the seasonal greenness, so one month alone does not describe the year. Only the
    months calculated in both years count, so a cloudy month does not look like a change."""
    ready = {m["month"]: m for m in months if m["status"] == "calculated" and not m["partial"]}
    if not ready:
        return None
    window = [max(ready)]
    while len(window) < 12:
        window.append(previous_month(window[-1]))
    before = {m: f"{int(m[:4]) - 1}{m[4:]}" for m in window}
    shared = [m for m in window if m in ready and before[m] in ready]
    if len(shared) < 6:
        return None
    mean = lambda names, field: round(sum(ready[m][field] for m in names) / len(names), 4)
    return {"first_month": window[-1], "last_month": window[0], "months": len(shared),
            "biomass_t_ha": mean(shared, "biomass_t_ha"), "co2_t_ha": mean(shared, "co2_t_ha"),
            "previous_co2_t_ha": mean([before[m] for m in shared], "co2_t_ha")}


def write_index(out):
    index = []
    for path in sorted(out.glob("*-*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        ready = [m for m in d["months"] if m["status"] == "calculated"]
        latest = next((m for m in reversed(ready) if not m["partial"]), ready[-1] if ready else None)
        index.append({**{k: d["territory"][k] for k in ("id", "name", "country", "master_area_ha", "geometry_sha256")},
                      "file": path.name, "first_month": d["months"][0]["month"], "last_month": d["months"][-1]["month"],
                      "months_calculated": len(ready), "generated_at": d["generated_at"], "annual": annual(d["months"]),
                      "latest": latest and {k: latest[k] for k in ("month", "partial", "ndvi_mean", "coverage_pct", "area_valid_ha", "biomass_t", "biomass_t_ha", "co2_t", "co2_t_ha")}})
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--territory", nargs="+", default=["all"], help="Identifiers of the master, or all")
    parser.add_argument("--start", required=True, help="First month, YYYY-MM")
    parser.add_argument("--end", required=True, help="Last month, YYYY-MM")
    parser.add_argument("--master-dir", help="Local copy of DeltaX-MRV/engine; the published master is read by default")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--out", required=True)
    parser.add_argument("--extend", action="store_true", help="Keep the months already in --out that precede --start")
    args = parser.parse_args()
    out = Path(args.out)
    results = run(args.territory, previous_month(args.start) if args.extend else args.start, args.end, args.master_dir, args.workers)
    if args.extend:
        results = {i: extend(json.loads((out / (i + ".json")).read_text(encoding="utf-8")), r) for i, r in results.items()}
    out.mkdir(parents=True, exist_ok=True)
    for ident, result in results.items():
        temporary = out / (ident + ".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        os.replace(temporary, out / (ident + ".json"))
    write_index(out)
    if any(m["status"] == "processing_error" for r in results.values() for m in r["months"]):
        raise SystemExit("Some months could not be processed; see the output")


if __name__ == "__main__":
    main()
