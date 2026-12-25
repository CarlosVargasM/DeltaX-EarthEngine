"""Shared numerical SoilGrids 2.0 archive for the canonical DeltaX territories.

Reads the official ISRIC WCS once per property, depth and statistic, and stores the
values at the reference point of every territory of the DeltaX-MRV master. Consumers
read data/soilgrids/territories.json; they do not query the provider again.

Usage: python scripts/soilgrids_archive.py [--mrv PATH_TO_DELTAX_MRV] [--out FILE]
"""
import argparse
import concurrent.futures
import hashlib
import json
import math
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MRV = "https://raw.githubusercontent.com/CarlosVargasM/DeltaX-MRV/main/"
# Mapped integer -> conventional unit, https://docs.isric.org/globaldata/soilgrids/
PROPERTIES = {
    "phh2o": (10, "pH"), "soc": (10, "g/kg"), "bdod": (100, "kg/dm3"), "sand": (10, "%"),
    "silt": (10, "%"), "clay": (10, "%"), "cec": (10, "cmol(c)/kg"),
}
DEPTHS = ("0-5", "5-15", "15-30", "30-60", "60-100", "100-200")
STATISTICS = ("mean", "Q0.05", "Q0.95")
MARGIN = 0.01


def territories(masters, geometries, sites):
    """Reference points of the master; a territory without a point is kept with null coordinates."""
    published = {s["id"]: s for s in sites}
    rows = []
    for item in masters:
        ident = item["id"]
        reference = (geometries["cooperatives"].get(ident) or {}).get("reference") or {}
        lon, lat, status = reference.get("lon"), reference.get("lat"), "master_reference"
        if lon is None or lat is None:
            site = published.get(ident, {})
            lon, lat, status = site.get("longitude"), site.get("latitude"), site.get("coordinate_status", "unavailable")
        rows.append({"id": ident, "name": item["name"], "country": item["country"], "longitude": lon,
                     "latitude": lat, "coordinate_status": status})
    return rows


def coverage_url(prop, depth, statistic, bounds):
    west, south, east, north = bounds
    crs = "http://www.opengis.net/def/crs/EPSG/0/4326"
    return "https://maps.isric.org/mapserv?" + urllib.parse.urlencode([
        ("map", f"/map/{prop}.map"), ("SERVICE", "WCS"), ("VERSION", "2.0.1"), ("REQUEST", "GetCoverage"),
        ("COVERAGEID", f"{prop}_{depth}cm_{statistic}"), ("FORMAT", "image/tiff"),
        ("SUBSET", f"long({west},{east})"), ("SUBSET", f"lat({south},{north})"),
        ("SUBSETTINGCRS", crs), ("OUTPUTCRS", crs)])


def download(url):
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "DeltaX-EarthEngine/1.0"})
            with urllib.request.urlopen(request, timeout=90) as response:
                content = response.read()
            if content[:2] not in (b"II", b"MM"):
                raise OSError("Not a TIFF: " + content[:200].decode("utf-8", "replace"))
            return content
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def sample(content, points):
    from rasterio.io import MemoryFile
    with MemoryFile(content) as memory, memory.open() as dataset:
        return [int(v[0]) for v in dataset.sample(points)]


def decode(raw, divisor):
    if raw is None or not math.isfinite(raw) or raw <= -32768 or raw >= 32767:
        return None
    return raw / divisor


def assemble(rows, raw):
    """raw[(property, depth, statistic)][id] -> integer. The WCS writes 0 outside the SoilGrids mask;
    pH is never 0, so a zero pH marks the cell as missing for every property."""
    result = []
    for row in rows:
        ident, values, missing = row["id"], {}, False
        for prop, (divisor, _) in PROPERTIES.items():
            values[prop] = []
            for depth in DEPTHS:
                masked = not raw.get(("phh2o", depth, "mean"), {}).get(ident)
                missing = missing or masked
                values[prop].append([None if masked else decode(raw[(prop, depth, s)].get(ident), divisor) for s in STATISTICS])
        result.append({**row, "status": "no_soilgrids_value_at_point" if missing else "available", "values": values})
    return result


def collect(rows):
    located = [r for r in rows if r["longitude"] is not None and r["latitude"] is not None]
    groups = {}
    for row in located:
        groups.setdefault(row["country"], []).append(row)
    jobs = [(country, prop, depth, statistic) for country in groups for prop in PROPERTIES for depth in DEPTHS for statistic in STATISTICS]

    def run(job):
        country, prop, depth, statistic = job
        points = [(r["longitude"], r["latitude"]) for r in groups[country]]
        lons, lats = zip(*points)
        bounds = (min(lons) - MARGIN, min(lats) - MARGIN, max(lons) + MARGIN, max(lats) + MARGIN)
        content = download(coverage_url(prop, depth, statistic, bounds))
        return job, dict(zip((r["id"] for r in groups[country]), sample(content, points))), hashlib.sha256(content).hexdigest()

    raw, digests = {}, {}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for (country, prop, depth, statistic), values, digest in pool.map(run, jobs):
            raw.setdefault((prop, depth, statistic), {}).update(values)
            digests[f"{country}/{prop}_{depth}cm_{statistic}"] = digest
    return raw, digests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mrv", help="local DeltaX-MRV checkout; default: published main branch")
    parser.add_argument("--out", default=str(ROOT / "data" / "soilgrids" / "territories.json"))
    args = parser.parse_args()

    def load(path):
        content = (Path(args.mrv) / path).read_bytes() if args.mrv else urllib.request.urlopen(MRV + path, timeout=60).read()
        return json.loads(content)

    rows = territories(load("engine/DeltaX-Master-Cooperatives.json"), load("engine/DeltaX-Master-Geometries.json"),
                       load("docs/territories/additional-sites.json"))
    raw, digests = collect(rows)
    report = {
        "schema": 1, "source": "ISRIC SoilGrids 2.0", "service": "https://maps.isric.org/ (WCS 2.0.1)",
        "documentation": "https://docs.isric.org/globaldata/soilgrids/", "doi": "10.5194/soil-7-217-2021", "license": "CC BY 4.0",
        "nature": "modelled 250 m grid prediction at the reference point; not a field measurement nor a territorial average",
        "resolution_m": 250, "sampling": "nearest cell of the WCS response in EPSG:4326",
        "statistics": list(STATISTICS), "interval": "Q0.05-Q0.95 is the 90% prediction interval",
        "depths_cm": list(DEPTHS), "properties": {k: {"divisor": d, "unit": u} for k, (d, u) in PROPERTIES.items()},
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "territories": assemble(rows, raw), "coverage_sha256": digests,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    states = [t["status"] for t in report["territories"]]
    print(json.dumps({"territories": len(states), "available": states.count("available"), "coverages": len(digests), "bytes": out.stat().st_size}))


if __name__ == "__main__":
    main()
