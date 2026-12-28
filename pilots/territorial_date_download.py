"""Territorial date-window adapter; preserve the existing numerical engine and SQL schema."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import argparse, json, sys, time
from pathlib import Path
from types import SimpleNamespace
from shapely.ops import unary_union
import panama_numeric as engine
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from central_sql_inventory import inventory, ArchiveError

def territories(country, master_dir):
    """Every territory of the country in the master, whatever their number."""
    from territorial_stock import load_territories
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
    p.add_argument("--inventory-only", action="store_true", help="Read the existing SQL and validate master geometry without any provider access")
    p.add_argument("--initialize-empty", action="store_true", help="Explicit initial acquisition of a genuinely new archive; never use for resuming")
    p.add_argument("--until", type=float, help="Stop between two groups of bands at this time (seconds since 1970) and keep the rest pending")
    p.add_argument("--min-free-gb", type=float, help="Stop in the same way when the disk has less free space")
    a = p.parse_args()
    today = datetime.now(ZoneInfo("America/Santiago")).date()
    if not date.fromisoformat(a.start) < date.fromisoformat(a.end) <= today:
        p.error("Invalid date window: the start must precede the end, and the end cannot be in the future")
    geoms = territories(a.country, a.master_dir)
    path = Path(a.output)
    if path.exists():
        try:
            print("SQL_INVENTORY", json.dumps(inventory(path, a.source, geoms), sort_keys=True), flush=True)
        except ArchiveError as exc:
            p.error(str(exc))
    elif a.inventory_only or not a.initialize_empty:
        p.error("Existing SQL not found; refusing automatic initialization")
    if a.inventory_only:
        return
    print("TERRITORIES", sorted(geoms), flush=True)
    engine.geometry = lambda: geoms
    engine.run(SimpleNamespace(source=a.source, start=a.start, end=a.end, output=a.output,
                               max_seconds=None if a.until is None else a.until - time.time(), min_free_gb=a.min_free_gb))

if __name__ == "__main__":
    main()

