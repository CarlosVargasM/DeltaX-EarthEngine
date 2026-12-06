"""Independent SatWeave/PARDIG smoke test; no MRV output reuse."""
import json
import sys
from pathlib import Path

import numpy as np
import xarray as xr
from shapely.geometry import shape
from san_carlos_10ha import source_geometry

STAMP = "20260901T120000"  # Common historical frame; not a current forecast.
CONFIG = {
    "satweave": ("satweave_1", f"zarr/2026_to_present/{STAMP}/mosaic.zarr", "mosaic_11200_nm", "K"),
    "pardig": ("pardig_1", f"NRT/zarr/2026_to_present/{STAMP}/predictions.zarr", "precipitation", "m/h"),
}

def run(name):
    bucket, prefix, variable, units = CONFIG[name]
    # Reuse the exact immutable approved geometry, not MRV imagery or results.
    centroid = shape(source_geometry()).centroid
    uri = f"gs://{bucket}/{prefix}"
    ds = xr.open_zarr(uri, storage_options={"token": "google_default"}, consolidated=False, chunks=None)
    try:
        sample = ds[variable].sel(latitude=centroid.y, longitude=centroid.x % 360, method="nearest").squeeze(drop=True)
        if sample.ndim:
            raise ValueError("Expected a single observation")
        raw = float(sample.values)
        if not np.isfinite(raw) or (name == "pardig" and raw < 0):
            raise ValueError("Missing or invalid observation")
        result = {
            "pilot": "PILOT-10HA", "source": name, "timestamp_utc": "2026-09-01T12:00:00Z",
            "dataset_uri": uri, "variable": variable, "native_resolution_degrees": 0.1,
            "sampling": "nearest native grid cell to polygon centroid; not a farm-scale measurement",
            "raw": raw, "raw_units": units,
            "value": raw - 273.15 if name == "satweave" else raw * 1000,
            "units": "degC brightness temperature (not air temperature)" if name == "satweave" else "mm/h instantaneous estimate",
            "status": "data_read", "license": "CC BY 4.0", "experimental": True,
        }
        path = Path("weather-smoke") / f"{name}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result), flush=True)
    finally:
        ds.close()

if __name__ == "__main__":
    run(sys.argv[1])
