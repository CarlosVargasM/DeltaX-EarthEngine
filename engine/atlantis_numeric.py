"""DeltaX adapter for Atlantis' original numeric aggregation; no raster I/O."""
import argparse
import json
import math
from datetime import date
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from atlantis.layers.aggregation import aggregate_layer

VERSION = "0.1.0rc2"
UPSTREAM = "https://github.com/opageo/atlantis/tree/69f0ef1c268c5ac76a81c99ea63c1f13df17e825"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def day(value):
    require(isinstance(value, str), "Date must be YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    require(parsed.isoformat() == value, "Date must be YYYY-MM-DD")
    return parsed


def aggregate(payload):
    """Equal-weight date observations, with missing data excluded.
    No area estimate from time-averaged fractions or observation frequencies.
    Input must already contain valid numeric data clipped to nonoverlapping
    territory intersections (not raster images or arbitrary whole-grid areas).
    """
    require(version("opageo-atlantis") == VERSION, "Unverified Atlantis release")
    require(isinstance(payload, dict), "Expected JSON object")
    require(payload.get("country") in ("SV", "PE", "DO", "PA"), "Unsupported country")
    require(nonempty(payload.get("territory")), "Territory ID required")
    require(payload.get("kind") in ("observed", "synthetic"), "Evidence kind required")
    source = payload.get("source")
    require(nonempty(source) and urlsplit(source).scheme == "https" and bool(urlsplit(source).hostname), "HTTPS provenance required")
    as_of = day(payload.get("as_of"))
    require(payload.get("sensor") in ("VIIRS", "MODIS", "GFM"), "Invalid sensor")
    basis = payload.get("fraction_basis")
    require(basis in ("spatial_area_fraction", "observation_frequency"), "Explicit input fraction basis required")
    dates = payload.get("dates")
    require(isinstance(dates, list) and 1 <= len(dates) <= 90, "Require 1–90 observation dates")
    days = [day(item) for item in dates]
    require(days == sorted(set(days)), "Dates must be sorted and unique")
    require((days[-1] - days[0]).days < 90 and days[-1] <= as_of, "Date window invalid")
    cells = payload.get("cells")
    require(isinstance(cells, list) and 1 <= len(cells) <= 50000, "Require 1–50000 numeric cells")
    seen = set()
    columns = []
    for cell in cells:
        require(isinstance(cell, dict) and nonempty(cell.get("id")) and cell["id"] not in seen, "Unique cell ID required")
        seen.add(cell["id"])
        require(number(cell.get("area_ha")) and cell["area_ha"] > 0, "Positive clipped area required")
        vals = cell.get("values")
        require(isinstance(vals, list) and len(vals) == len(dates), "One value or null per date")
        for x in vals:
            require(x is None or (number(x) and 0 <= x <= 1), "Fractions must be 0–1 or null")
            if basis == "observation_frequency":
                require(x is None or x in (0, 1), "Frequency mode needs one binary flag or null per observation date; not pre-averaged ratios")
        columns.append([np.nan if x is None else x for x in vals])
    stack = np.asarray(columns, dtype=np.float32).T[:, None, :]
    # ORIGINAL Atlantis function. Arithmetic mean equally weights available dates.
    values = aggregate_layer(stack, "nanmean")[0]
    counts = np.isfinite(stack).sum(axis=0)[0]
    result = {k: payload[k] for k in ("country", "territory", "kind", "source", "as_of", "sensor")}
    result.update(method="flood", fraction_basis=("temporal_mean_spatial_fraction" if basis == "spatial_area_fraction" and len(dates) > 1 else basis),
                  date=dates[-1], window_start=dates[0], window_end=dates[-1], dates=dates,
                  aggregation={"package": "opageo-atlantis", "version": VERSION, "function": "atlantis.layers.aggregation.aggregate_layer", "operator": "nanmean", "source": UPSTREAM},
                  cells=[{"id": c["id"], "area_ha": c["area_ha"], "flood_fraction": None if not np.isfinite(v) else float(v), "valid_observations": int(n)} for c, v, n in zip(cells, values, counts)])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = aggregate(json.loads(args.input.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
