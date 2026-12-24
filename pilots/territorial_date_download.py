"""Territorial date-window adapter; preserve the existing numerical engine and SQL schema."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import argparse, base64, gzip, hashlib, json, sqlite3
from pathlib import Path
from types import SimpleNamespace
from shapely.geometry import shape, mapping
from shapely.ops import unary_union
import panama_numeric as engine

def territories(country, master_dir):
    if country == "PA":
        return engine.geometry()
    p = Path(master_dir)
    registry = json.loads((p / "DeltaX-Master-Cooperatives.json").read_text())
    geometries = json.loads((p / "DeltaX-Master-Geometries.json").read_text())["cooperatives"]
    ids = {r["id"] for r in registry if r["country"] == "SV"}
    assert ids == {f"SV-{i:02d}" for i in range(1, 26)} == set(geometries)
    out = {}
    for tid in sorted(ids):
        record = geometries[tid]
        raw = gzip.decompress(base64.b64decode(record["geometry_gzip"]))
        assert hashlib.sha256(raw).hexdigest() == record["sha256"], tid
        geo = json.loads(raw)
        g = unary_union([shape(f["geometry"]) for f in geo["features"]])
        assert g.is_valid and not g.is_empty, tid
        out[tid] = g
    return out

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--country", choices=["SV", "PA"], required=True)
    p.add_argument("--source", choices=[s[0] for s in engine.SOURCES if s[1] == "C"], required=True)
    p.add_argument("--master-dir", default="mrv/engine")
    p.add_argument("--output", required=True)
    p.add_argument("--start", default="2026-12-01")
    p.add_argument("--end", default=datetime.now(ZoneInfo("America/Santiago")).date().isoformat(), help="Exclusive end date")
    a = p.parse_args()
    today = datetime.now(ZoneInfo("America/Santiago")).date()
    if not date(2026,12,1) <= date.fromisoformat(a.start) < date.fromisoformat(a.end) <= today:
        p.error("Invalid authorized date window")
    geoms = territories(a.country, a.master_dir)
    if Path(a.output).exists():
        with sqlite3.connect(a.output) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            for tid, raw in db.execute("SELECT id,geometry FROM territory"):
                assert tid in geoms and shape(json.loads(raw)).equals(geoms[tid]), tid
    print("AUTHORIZED_TERRITORIES", sorted(geoms), flush=True)
    engine.geometry = lambda: geoms
    engine.run(SimpleNamespace(source=a.source, start=a.start, end=a.end, output=a.output))

if __name__ == "__main__":
    main()
