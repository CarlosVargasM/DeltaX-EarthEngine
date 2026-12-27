"""Wind-only view of a refinement whose wind meets the 5 % criterion and whose rain or water do not.

It reads the retained evidence of panama-cfd-integrated: nothing is simulated again. The gate of that workflow and
the one of DeltaX-PeopleOps still require every field and are not changed. Only the three heights compared between
meshes are written, inside the territory and at the instant of the criterion. Rain and water are never written.
"""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

import numpy as np

HEIGHTS = (10, 30, 60)
THRESHOLD = .05
SECONDS = 30.


def require(ok, message):
    if not ok:
        raise ValueError(message)


def gate(report, meta, territory):
    """Two last meshes of a refinement whose wind agrees at every compared height."""
    trials = report.get("trials", [])
    require(meta.get("territory") == territory, "territory mismatch")
    require(report.get("relative_rms_threshold") == THRESHOLD, "the criterion is not the approved 5 %")
    require(len(trials) >= 3, "at least three meshes")
    require(all(t["numerical"].get("numerical_acceptance") is True for t in trials), "numerical acceptance missing")
    last = trials[-1]
    require(last["dz_m"] == meta.get("dz_m") and last["dz_m"] * 2 == trials[-2]["dz_m"], "vertical spacing mismatch")
    fields = last["comparison_with_previous"]
    for height in HEIGHTS:
        value = fields[f"wind_{height}m"]["relative"]
        require(np.isfinite(value) and 0 <= value <= THRESHOLD, f"the wind at {height} m does not meet the criterion")
    return trials[-2], last


def final_frame(trial, folder):
    """Last frame of a mesh, with the checksum recorded when it was calculated."""
    path = sorted((folder / "runs" / trial["run_id"]).glob("frame_*.npz"))[-1]
    with sqlite3.connect((folder / "registry.sqlite").resolve().as_uri() + "?mode=ro", uri=True) as c:
        row = c.execute("SELECT sha256 FROM cfd_run_assets WHERE run_id=? AND relative_path=?", (trial["run_id"], path.name)).fetchone()
    require(row and hashlib.sha256(path.read_bytes()).hexdigest() == row[0], "the frame differs from its registered checksum")
    with np.load(path) as f:
        require(abs(float(f["time_s"]) - SECONDS) < 1e-6, "the frame is not the instant of the criterion")
    return path


def build(evidence, sources, territory, master, run_id):
    from shapely.geometry import shape
    from panama_cfd_integrated import comparison, final_metrics
    from panama_native_terrain import reconstruct, read_native

    report = json.loads((evidence / "vertical_convergence.json").read_text())
    folder = evidence / "vertical_trials"
    finest = folder / f"dz_{report['trials'][-1]['dz_m']}"
    meta = json.loads((finest / "source_provenance.json").read_text())
    previous, last = gate(report, meta, territory)
    with np.load(finest / "archived_layers.npz") as f:
        inside = f["inside"].astype(bool)
    coarse = final_metrics(final_frame(previous, folder / f"dz_{previous['dz_m']}"), inside)
    fine = final_metrics(final_frame(last, finest), inside)
    again = comparison(coarse, fine)
    for height in HEIGHTS:  # The published differences are recalculated from the evidence, not copied.
        name = f"wind_{height}m"
        require(abs(again[name]["relative"] - last["comparison_with_previous"][name]["relative"]) < 1e-9, f"{name} is not reproduced")

    official = shape(json.loads(master.read_text(encoding="utf-8"))["additional_sites"][territory]["geometry"])
    used = read_native(sources / "dem/panama-dem_copernicus.sqlite", territory, "DEM")[1]
    difference = used.symmetric_difference(official).area / official.area
    require(difference < 1e-3, f"the simulated area differs {difference:.2%} from the master")

    mesh = reconstruct(sources, meta)
    j, i = np.nonzero(inside)
    winds = {}
    for height in HEIGHTS:
        w = fine[f"wind_{height}m"]
        require(np.isfinite(w).all(), "missing wind")
        speed = np.linalg.norm(w, axis=0)
        winds[str(height)] = {
            "uvw": np.round(w, 3).tolist(), "mean_m_s": round(float(speed.mean()), 3), "min_m_s": round(float(speed.min()), 3),
            "max_m_s": round(float(speed.max()), 3), "mesh_difference": again[f"wind_{height}m"]["relative"]}
    hour = meta["selected_hour"]
    return {
        "schema": "deltax-wind-only/1", "territory": territory, "name": meta["name"],
        "source": {"repository": "CarlosVargasM/DeltaX-EarthEngine", "run": run_id, "cfd_run": last["run_id"]},
        "seconds": SECONDS, "threshold": THRESHOLD, "dx_m": meta["dx_m"], "dz_m": meta["dz_m"], "compared_dz_m": previous["dz_m"],
        "weather": {"stamp_ms": hour["stamp_ms"], "reference": meta["weather_reference"], "local": meta["weather_is_local"],
                    "u10": hour["u_component_of_wind_10m"], "v10": hour["v_component_of_wind_10m"]},
        "not_shown": {k: v["relative"] for k, v in again.items() if not k.startswith("wind_") and v["relative"] > THRESHOLD},
        "physical_validation": False, "master_difference": difference,
        "nx": inside.shape[1], "ny": inside.shape[0], "cells": (j * inside.shape[1] + i).tolist(), "winds": winds,
        "relief": {**{k: mesh[k] for k in ("vertices", "faces", "normals", "classes", "boundaries")}, "summary": mesh["summary"]},
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--sources", type=Path, required=True)
    p.add_argument("--master", type=Path, required=True)
    p.add_argument("--territory", required=True)
    p.add_argument("--run", type=int, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    view = build(a.evidence, a.sources, a.territory, a.master, a.run)
    a.out.write_text(json.dumps(view, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print("WIND_ONLY", a.out.stat().st_size, len(view["cells"]), {h: {k: v for k, v in w.items() if k != "uvw"} for h, w in view["winds"].items()},
          "not shown", view["not_shown"], "master difference", view["master_difference"])


if __name__ == "__main__":
    main()
