"""Independent Earth Engine NDVI recovery on pinned MRV FTW candidate geometry."""
import base64
import gzip
import hashlib
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ee
import google.auth
import numpy as np
from google.auth.transport.requests import Request
from pyproj import Transformer
from rasterio.features import geometry_mask
from rasterio.io import MemoryFile
from rasterio.warp import transform_geom
from shapely.geometry import box, shape
from shapely.ops import transform

from formula_inputs import estimate
from san_carlos_monthly import groups, setup

COLLECTION = "COPERNICUS/S2_SR_HARMONIZED"
AREA_CRS = "EPSG:32616"
SCOPES = Path(__file__).with_name("gee-cooperative-scopes.json")


def extract(image, polygon):
    crs = image.select("B4").projection().getInfo()["crs"]
    if crs not in {"EPSG:32615", "EPSG:32616"}:
        raise ValueError("Unexpected Sentinel-2 native grid")
    native = transform_geom("EPSG:4326", crs, polygon)
    west, south, east, north = shape(native).bounds
    west, south = (math.floor(value / 10) * 10 for value in (west, south))
    east, north = (math.ceil(value / 10) * 10 for value in (east, north))
    grid = {
        "crsCode": crs,
        "dimensions": {"width": (east - west) // 10, "height": (north - south) // 10},
        "affineTransform": {"scaleX": 10, "shearX": 0, "translateX": west,
                            "shearY": 0, "scaleY": -10, "translateY": north},
    }
    raw = image.select(["B4", "B8", "SCL"]).toInt32().unmask(-9999, sameFootprint=False)
    blob = ee.data.computePixels({"expression": raw, "fileFormat": "GEO_TIFF", "grid": grid})
    with MemoryFile(blob) as memory, memory.open() as raster:
        if str(raster.crs) != crs or raster.count != 3 or raster.res != (10, 10):
            raise ValueError("Unexpected Earth Engine output grid")
        red, nir, scl = raster.read().astype(np.float64)
        inside = geometry_mask([native], out_shape=red.shape, transform=raster.transform, invert=True)
        affine = raster.transform
    denominator = nir + red
    eligible = inside & np.isin(scl, [4, 5]) & (red >= 0) & (nir >= 0) & (denominator > 0)
    values = np.full(red.shape, np.nan)
    values[eligible] = (nir[eligible] - red[eligible]) / denominator[eligible]
    if np.any(np.abs(values[eligible]) > 1):
        raise ValueError("NDVI outside mathematical bounds")
    valid = eligible & (values >= 0)
    coverage = float(valid.sum() / inside.sum()) if inside.any() else 0.0
    return crs, affine, values, valid, coverage, hashlib.sha256(blob).hexdigest()


def month_report(cooperative, month):
    record = json.loads(SCOPES.read_text())[cooperative]
    geometry_bytes = gzip.decompress(base64.b64decode(record["geometry_gzip"]))
    if hashlib.sha256(geometry_bytes).hexdigest() != record["sha256"]:
        raise ValueError("MRV candidate geometry digest mismatch")
    original = json.loads(geometry_bytes)
    if original["metadata"]["scope"] != cooperative + "-FTW-CANDIDATES":
        raise ValueError("MRV candidate scope mismatch")
    credentials, _ = google.auth.default(scopes=[
        "https://www.googleapis.com/auth/earthengine",
        "https://www.googleapis.com/auth/cloud-platform",
    ])
    credentials.refresh(Request())
    ee.Initialize(credentials=credentials, project=os.environ["GEE_PROJECT_ID"])
    db, _, parameters, config = setup()
    threshold = float(parameters["min_coverage"])
    limit = int(parameters["catalogue_limit"])
    start = datetime.strptime(month, "%Y-%m").date()
    next_month = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    end = min(next_month, datetime.now(timezone.utc).date() + timedelta(days=1))
    results = []
    for key, polygon in groups(original["features"]):
        area_geometry = shape(transform_geom("EPSG:4326", AREA_CRS, polygon))
        result = {"group": key, "area_ha": area_geometry.area / 10000, "status": "no_data", "attempts": []}
        results.append(result)
        region = ee.Geometry(polygon, proj="EPSG:4326", geodesic=False)
        catalogue = ee.ImageCollection(COLLECTION).filterBounds(region).filterDate(
            start.isoformat(), end.isoformat()).sort("system:time_start", False)
        count = catalogue.size().getInfo()
        if count >= limit:
            raise ValueError("Earth Engine catalogue exceeds the MRV limit")
        items = catalogue.toList(count) if count else None
        errors = 0
        for i in range(count):
            image = ee.Image(items.get(i))
            metadata = image.toDictionary(["system:index", "system:time_start", "PRODUCT_ID"]).getInfo()
            attempt = {"scene_id": metadata.get("system:index"), "product_id": metadata.get("PRODUCT_ID"),
                       "date": datetime.fromtimestamp(metadata["system:time_start"] / 1000, timezone.utc).date().isoformat()}
            result["attempts"].append(attempt)
            try:
                crs, affine, values, valid, coverage, digest = extract(image, polygon)
            except (ee.EEException, ValueError) as error:
                errors += 1
                attempt["error_type"] = type(error).__name__
                continue
            attempt.update(coverage=coverage, native_crs=crs, pixel_sha256=digest)
            if coverage < threshold:
                continue
            area_transform = None if crs == AREA_CRS else Transformer.from_crs(
                crs, AREA_CRS, always_xy=True).transform
            areas, biomass, carbon, co2 = [], [], [], []
            for row, col in np.argwhere(valid):
                x, y = affine * (int(col), int(row))
                pixel = box(x, y - 10, x + 10, y)
                if area_transform:
                    pixel = transform(area_transform, pixel)
                area = pixel.intersection(area_geometry).area / 10000
                if area <= 0:
                    continue
                estimate_row = estimate(db, {"NDVI": float(values[row, col])}, area, config)
                if estimate_row["status"] != "calculated":
                    continue
                areas.append(area)
                biomass.append(estimate_row["biomass_t"])
                carbon.append(estimate_row["carbon_t"])
                co2.append(estimate_row["co2_t"])
            if areas:
                measured_area = math.fsum(areas)
                if measured_area > result["area_ha"] + 1e-5:
                    raise ValueError("Area overlap")
                result.update(status="calculated", area_valid_ha=measured_area,
                              biomass_t=math.fsum(biomass), carbon_t=math.fsum(carbon),
                              co2_t=math.fsum(co2), **attempt)
                break
        if result["status"] != "calculated" and errors:
            result["status"] = "processing_error"
    accepted = [item for item in results if item["status"] == "calculated"]
    report = {
        "cooperative_id": cooperative, "month": month, "geometry_sha256": record["sha256"],
        "partial": end < next_month, "cutoff": (end - timedelta(days=1)).isoformat(),
        "scope": original["metadata"]["scope"], "model": "SQL056 v2", "source": COLLECTION,
        "comparison": "Independent NDVI-only recovery; no six-index MRV audit or common-support change",
        "status": "calculated" if accepted else ("processing_error" if any(
            item["status"] == "processing_error" for item in results) else "no_data"),
        "area_ha": math.fsum(item["area_ha"] for item in results),
        "area_valid_ha": math.fsum(item["area_valid_ha"] for item in accepted),
        "biomass_t": math.fsum(item["biomass_t"] for item in accepted) if accepted else None,
        "carbon_t": math.fsum(item["carbon_t"] for item in accepted) if accepted else None,
        "co2_t": math.fsum(item["co2_t"] for item in accepted) if accepted else None,
        "groups": results,
    }
    output = Path("gee-cooperative-results")
    output.mkdir(exist_ok=True)
    (output / "result.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(cooperative, month, report["status"], report["area_valid_ha"], report["co2_t"], flush=True)


if __name__ == "__main__":
    month_report(os.environ["COOPERATIVE"], os.environ["MONTH"])
