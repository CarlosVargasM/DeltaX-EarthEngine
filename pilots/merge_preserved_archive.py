"""Continue an acquisition from the preserved copies in data/native-archives. No provider access.

The artifact of the last run may lack observations that were recovered later and preserved in the
repository. Only complete bands that the working SQL does not have are copied: a band already done is
never changed, and the preserved files are only read.
"""
import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from shapely.geometry import shape

ARCHIVES = Path(__file__).resolve().parents[1] / "data" / "native-archives"
KEY = "territory=? AND source=? AND asset=? AND band=?"


def preserved(root, name):
    """Preserved files of a partition such as PA-s2_l2.sqlite, with their expected SHA-256."""
    for path in sorted(Path(root).rglob("manifest*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("original_name", row.get("file", "").removesuffix(".gz")) != name:
            continue
        for source in sorted(path.parent.glob("*.sqlite.gz")):
            yield source, row.get("sha256") or row["sqlite_sha256"]


def unpack(source, expected, target):
    with gzip.open(source, "rb") as packed, target.open("wb") as out:
        shutil.copyfileobj(packed, out)
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Hash mismatch: {source}")
    with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"SQLite integrity check failed: {source}")


def same_geometry(db):
    """Observations of another version of a territory are never mixed."""
    pairs = db.execute("SELECT a.geometry,b.geometry FROM main.territory a JOIN extra.territory b USING(id)")
    return all(a == b or shape(json.loads(a)).equals(shape(json.loads(b))) for a, b in pairs)


def merge(working, extra):
    """Copy the complete bands that are missing, all of them or none. Returns bands and observations."""
    with closing(sqlite3.connect(working, isolation_level=None)) as db:
        db.execute("ATTACH DATABASE ? AS extra", (str(extra),))
        if not same_geometry(db):
            return None
        missing = db.execute("""SELECT territory,source,asset,band FROM extra.progress p WHERE status='done' AND NOT EXISTS
            (SELECT 1 FROM main.progress q WHERE q.territory=p.territory AND q.source=p.source AND q.asset=p.asset
             AND q.band=p.band AND q.status='done')""").fetchall()
        rows = 0
        db.execute("BEGIN IMMEDIATE")
        try:
            for key in missing:
                tid, source, asset, band = key
                db.execute("INSERT OR IGNORE INTO main.territory SELECT * FROM extra.territory WHERE id=?", (tid,))
                db.execute("INSERT OR IGNORE INTO main.acquisition SELECT * FROM extra.acquisition WHERE source=? AND asset=?", (source, asset))
                db.execute("INSERT OR IGNORE INTO main.grid SELECT * FROM extra.grid WHERE id IN (SELECT grid FROM extra.variable WHERE source=? AND asset=? AND band=?)", (source, asset, band))
                db.execute("INSERT OR IGNORE INTO main.variable SELECT * FROM extra.variable WHERE source=? AND asset=? AND band=?", (source, asset, band))
                db.execute("DELETE FROM main.observation WHERE " + KEY, key)
                rows += db.execute("INSERT INTO main.observation SELECT * FROM extra.observation WHERE " + KEY, key).rowcount
                db.execute("INSERT OR REPLACE INTO main.progress SELECT * FROM extra.progress WHERE " + KEY, key)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return len(missing), rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--working", type=Path, required=True, help="SQL of the partition, COUNTRY-SOURCE.sqlite; created when only a preserved copy exists")
    parser.add_argument("--archives", type=Path, default=ARCHIVES)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        for number, (source, expected) in enumerate(preserved(args.archives, args.working.name)):
            extra = Path(folder).resolve() / f"{number}.sqlite"
            unpack(source, expected, extra)
            if not args.working.exists():
                shutil.copyfile(extra, args.working)
                print("PRESERVED_BASE", expected, flush=True)
                continue
            result = merge(args.working, extra)
            if result is None:
                print(f"::warning::Preserved copy {expected[:12]} belongs to another version of the geometry; not used", flush=True)
            else:
                print("PRESERVED_MERGE", json.dumps({"sha256": expected, "bands": result[0], "observations": result[1]}), flush=True)
            extra.unlink()
    if not args.working.exists():
        raise SystemExit("::error::Existing SQL archive unavailable; no automatic initialization")


if __name__ == "__main__":
    main()
