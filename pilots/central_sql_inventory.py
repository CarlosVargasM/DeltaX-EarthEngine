"""Inspect existing native numerical SQL before acquisition, without writing to it."""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class ArchiveError(RuntimeError):
    """Existing archive is unavailable, inconsistent, or not the requested partition."""


def _utc(stamp):
    return datetime.fromtimestamp(float(stamp) / 1000, timezone.utc).isoformat() if stamp is not None else None


def inventory(path, source, geometries=None):
    """Return stored coverage and reusability, not a claim of full provider/date coverage.

    Check the actual observation counts against each completed band. Pending or
    failed bands remain pending; a valid zero-cell band remains completed.
    No SQL database is created, altered or repaired by this operation.
    """
    path = Path(path)
    if not path.is_file():
        raise ArchiveError("Existing SQL archive unavailable; acquisition not started")
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ArchiveError("SQLite integrity check failed")
            # Check the exact native identity constraints, not only the table names.
            expected_keys = {
                "territory": ("id",),
                "acquisition": ("source", "asset"),
                "grid": ("id",),
                "variable": ("source", "asset", "band"),
                "observation": ("territory", "source", "asset", "band", "grid", "col", "row"),
                "progress": ("territory", "source", "asset", "band"),
            }
            for table, key in expected_keys.items():
                columns = db.execute(f"PRAGMA table_info({table})").fetchall()
                found = tuple(row[1] for row in sorted((r for r in columns if r[5]), key=lambda r: r[5]))
                if found != key:
                    raise ArchiveError(f"Unexpected native key for {table}")
            for table in ("acquisition", "variable", "observation", "progress"):
                if db.execute(f"SELECT 1 FROM {table} WHERE source IS NULL OR source != ? LIMIT 1", (source,)).fetchone():
                    raise ArchiveError("SQL contains a different source than requested")
            territory_rows = db.execute("SELECT id,geometry FROM territory ORDER BY id").fetchall()
            if geometries is not None:
                from shapely.geometry import shape
                for tid, raw in territory_rows:
                    if tid not in geometries or not shape(json.loads(raw)).equals(geometries[tid]):
                        raise ArchiveError(f"Archive territory differs from master: {tid}")
            for table in ("observation", "progress"):
                if db.execute(f"""SELECT 1 FROM {table} t LEFT JOIN territory g ON t.territory=g.id
                                    WHERE g.id IS NULL LIMIT 1""").fetchone():
                    raise ArchiveError(f"Orphan territory in {table}")
            bad = db.execute("""
                SELECT p.territory,p.asset,p.band
                FROM progress p LEFT JOIN observation o
                ON o.territory=p.territory AND o.source=p.source AND o.asset=p.asset AND o.band=p.band
                WHERE p.status='done'
                GROUP BY p.territory,p.source,p.asset,p.band,p.expected,p.valid
                HAVING p.expected IS NULL OR p.valid IS NULL OR p.expected<0 OR p.valid<0
                    OR count(o.territory)!=p.expected
                    OR coalesce(sum(CASE WHEN o.valid=1 AND o.value IS NOT NULL THEN 1 ELSE 0 END),0)!=p.valid
                    OR sum(CASE WHEN o.territory IS NOT NULL AND
                      (o.valid NOT IN (0,1) OR (o.valid=0 AND o.value IS NOT NULL) OR (o.valid=1 AND o.value IS NULL))
                      THEN 1 ELSE 0 END)>0
                LIMIT 1
            """).fetchone()
            if bad:
                raise ArchiveError(f"Completed band disagrees with stored observations: {bad}")
            if db.execute("""
                SELECT 1 FROM progress p LEFT JOIN acquisition a ON a.asset=p.asset AND a.source=p.source
                WHERE p.status='done' AND a.asset IS NULL LIMIT 1
            """).fetchone():
                raise ArchiveError("Completed band has no acquisition metadata")
            if db.execute("""
                SELECT 1 FROM progress p JOIN observation o
                ON o.territory=p.territory AND o.source=p.source AND o.asset=p.asset AND o.band=p.band
                LEFT JOIN variable v ON v.source=o.source AND v.asset=o.asset AND v.band=o.band AND v.grid=o.grid
                LEFT JOIN grid g ON g.id=o.grid
                WHERE p.status='done' AND (v.band IS NULL OR g.id IS NULL) LIMIT 1
            """).fetchone():
                raise ArchiveError("Completed band has no native grid or variable metadata")
            n, first, last = db.execute("""SELECT count(*),min(CAST(stamp AS REAL)),max(CAST(stamp AS REAL))
                FROM acquisition WHERE source=?""", (source,)).fetchone()
            progress = [{"territory": row[0], "status": row[1], "bands": row[2],
                         "expected": row[3], "valid": row[4]}
                        for row in db.execute("""SELECT territory,status,count(*),sum(expected),sum(valid)
                            FROM progress WHERE source=? GROUP BY territory,status ORDER BY territory,status""", (source,))]
            total, valid = db.execute("SELECT count(*),coalesce(sum(valid=1),0) FROM observation WHERE source=?", (source,)).fetchone()
            return {"source": source, "integrity": "ok", "acquisitions": n,
                    "first_stored_acquisition_utc": _utc(first), "last_stored_acquisition_utc": _utc(last),
                    "territories": [r[0] for r in territory_rows], "observations": total,
                    "valid_observations": valid, "completed_bands": sum(r["bands"] for r in progress if r["status"] == "done"),
                    "progress": progress, "coverage": "stored SQL only; provider completeness not established"}
        finally:
            db.close()
    except (sqlite3.Error, ValueError, OverflowError, OSError) as exc:
        raise ArchiveError("Existing SQL archive could not be verified") from exc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", required=True, help="Existing authorized SQL partition")
    p.add_argument("--source", required=True)
    args = p.parse_args()
    try:
        print(json.dumps(inventory(args.archive, args.source), sort_keys=True))
    except ArchiveError as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
