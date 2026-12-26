"""Territorial date-window adapter; preserve the existing numerical engine and SQL schema."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import argparse, json, sqlite3, sys
from pathlib import Path
from types import SimpleNamespace
from shapely.geometry import shape
from shapely.ops import unary_union
import panama_numeric as engine
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from territorial_stock import load_territories

def territories(country, master_dir):
    """Every territory of the country in the master, whatever their number."""
    found, _ = load_territories(master_dir)
    out = {i: unary_union(t["polygons"]) for i, t in sorted(found.items()) if t["country"] == country}
    if not out:
        raise ValueError("No territories of the country in the master: " + country)
    for tid, g in out.items():
        assert g.is_valid and not g.is_empty, tid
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
    if not date.fromisoformat(a.start) < date.fromisoformat(a.end) <= today:
        p.error("Invalid date window: the start must precede the end, and the end cannot be in the future")
    geoms = territories(a.country, a.master_dir)
    if Path(a.output).exists():
        with sqlite3.connect(a.output) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            for tid, raw in db.execute("SELECT id,geometry FROM territory"):
                assert tid in geoms and shape(json.loads(raw)).equals(geoms[tid]), tid
    print("TERRITORIES", sorted(geoms), flush=True)
    engine.geometry = lambda: geoms
    engine.run(SimpleNamespace(source=a.source, start=a.start, end=a.end, output=a.output))

if __name__ == "__main__":
    main()
