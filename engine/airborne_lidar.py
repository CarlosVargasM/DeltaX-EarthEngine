"""Airborne LiDAR summary (ground and canopy height) inside the territories of the DeltaX-MRV master.

The originals are read from the provider and are not republished: the dataset declares no redistribution licence.
Only cells of CELL_M metres with their statistics are written, with the hash of each original. A territory without
overlap is not written. Heights come from the provider's models; nothing is interpolated.
"""
import argparse
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from territorial_stock import load_territories

BASE = "https://smithsonian.dataone.org/datasets/ALS_Panama_2023/05_Parque_Natural_Metropolitano/"
SOURCE = {"provider": "Smithsonian ForestGEO", "doi": "10.60635/C3F593", "acquisition": "2023-05-26",
          "credit": "2023 high-resolution airborne LiDAR data, Smithsonian ForestGEO, doi:10.60635/C3F593. Funded by Smithsonian ForestGEO.",
          "files": {"ground": BASE + "04_Digital_Terrain_Model/TIFF/PNM_2023_05_26_dtm.tif",
                    "canopy": BASE + "07_Canopy_Height_Model/TIFF/PNM_2023_05_26_chm.tif"}}
CELL_M = 10


def summarize(ground, canopy, inside, transform, cell=CELL_M):
    """Statistics of every cell with at least half of its area measured inside the territory."""
    size = round(cell / transform.a)
    if abs(size * transform.a - cell) > 1e-6 or transform.a != -transform.e:
        raise ValueError("The cell is not a multiple of the original pixel")
    valid = inside & np.isfinite(ground) & np.isfinite(canopy)
    cells = []
    for row in range(0, ground.shape[0] - size + 1, size):
        for col in range(0, ground.shape[1] - size + 1, size):
            part = np.s_[row:row + size, col:col + size]
            ok = valid[part]
            if ok.mean() < .5:
                continue
            z, h = ground[part][ok], canopy[part][ok]
            x, y = transform * (col + size / 2, row + size / 2)
            cells.append([x, y, round(float(z.mean()), 2), round(float(h.mean()), 2), round(float(np.percentile(h, 95)), 2), round(float(ok.mean()), 3)])
    return cells, valid


def process(territory, paths, hashes):
    import rasterio
    import shapely
    from pyproj import Transformer
    from rasterio.features import geometry_mask
    from shapely.ops import unary_union
    layers = {}
    for name, path in paths.items():
        with rasterio.open(path) as src:
            layers[name] = (src.read(1, masked=True).filled(np.nan).astype("float64"), src.transform, src.crs)
    (ground, transform, crs), (canopy, other, crs2) = layers["ground"], layers["canopy"]
    if transform != other or crs != crs2 or ground.shape != canopy.shape or not crs.is_projected:
        raise ValueError("Ground and canopy do not share the grid")
    forward = Transformer.from_crs(4326, crs, always_xy=True)
    area = shapely.transform(unary_union(territory["polygons"]), forward.transform, interleaved=False)
    inside = geometry_mask([area], ground.shape, transform, invert=True) if area.intersects(shapely.box(*rasterio.transform.array_bounds(*ground.shape, transform))) else np.zeros(ground.shape, bool)
    cells, valid = summarize(ground, canopy, inside, transform)
    if not cells:
        return None
    lon, lat = forward.transform([c[0] for c in cells], [c[1] for c in cells], direction="INVERSE")
    pixel = transform.a ** 2 / 1e4
    return {"schema": "deltax.airborne-lidar/1", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "territory": {k: territory[k] for k in ("id", "name", "country", "scope", "geometry_sha256")},
            "source": {**SOURCE, "sha256": hashes}, "cell_m": CELL_M, "crs": crs.to_string(),
            "area_ha": round(area.area / 1e4, 3), "measured_ha": round(float(valid.sum()) * pixel, 3),
            "measured_pct": round(100 * float(valid.sum()) * pixel / (area.area / 1e4), 2),
            "ground_m": {k: round(float(f(ground[valid])), 2) for k, f in (("min", np.min), ("median", np.median), ("max", np.max))},
            "canopy_m": {"median": round(float(np.median(canopy[valid])), 2), "p95": round(float(np.percentile(canopy[valid], 95)), 2)},
            "interpretation": "Heights measured on 2023-05-26 over part of the territory. Not a tree inventory, biomass or current state.",
            "columns": ["lon", "lat", "ground_m", "canopy_mean_m", "canopy_p95_m", "measured_fraction"],
            "cells": [[round(a, 6), round(b, 6), *c[2:]] for a, b, c in zip(lon, lat, cells)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", help="Folder with ground.tif and canopy.tif already downloaded")
    parser.add_argument("--master-dir")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    territories, master = load_territories(args.master_dir)
    with tempfile.TemporaryDirectory() as folder:
        paths, hashes = {}, {}
        for name, url in SOURCE["files"].items():
            paths[name] = Path(args.originals or folder) / (name + ".tif")
            if not args.originals:
                with urlopen(url, timeout=120) as response:
                    paths[name].write_bytes(response.read())
            hashes[name] = hashlib.sha256(paths[name].read_bytes()).hexdigest()
        results = {i: process(t, paths, hashes) for i, t in territories.items() if t["country"] == "PA"}
    results = {i: r for i, r in results.items() if r}
    if not results:
        raise SystemExit("No territory of the master overlaps the survey")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for ident, result in results.items():
        result["master"] = master
        (out / (ident + ".json")).write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
        print(ident, len(result["cells"]), "cells", result["measured_ha"], "ha", result["measured_pct"], "%", result["ground_m"], result["canopy_m"])
    (out / "index.json").write_text(json.dumps([{**r["territory"], "file": i + ".json", "measured_pct": r["measured_pct"]} for i, r in results.items()], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
