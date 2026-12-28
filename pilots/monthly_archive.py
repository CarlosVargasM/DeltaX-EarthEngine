"""One SQL archive for each month and partition: which months are open, and how one is closed.

A month stays open until the 26th of the next one, because some products arrive weeks later. The 28th
it is verified, compressed and kept in a draft release. No provider access and no change of the SQL.
"""
import argparse
import hashlib
import json
import lzma
import re
import sqlite3
import subprocess
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

FIRST = "2026-12"  # The incremental archive starts here; its copies keep their former name
LAST_OPEN_DAY = 27  # The previous month is not requested after this day
ASSET_LIMIT = 2 * 1024 ** 3  # GitHub accepts smaller files in a release
COUNTRIES = ("PA", "SV")


def today_in_chile():
    return datetime.now(ZoneInfo("America/Santiago")).date()


def month_start(month):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("Month must be YYYY-MM: " + month)
    return date.fromisoformat(month + "-01")


def following(month):
    return (month_start(month) + timedelta(days=32)).strftime("%Y-%m")


def previous(month):
    return (month_start(month) - timedelta(days=1)).strftime("%Y-%m")


def window(month, today):
    """First day and exclusive last day of the month, without the current day."""
    return month_start(month), min(month_start(following(month)), today)


def open_months(today):
    """Months to download, the oldest first: it is the next one to be closed."""
    current = today.strftime("%Y-%m")
    months = [previous(current)] if today.day <= LAST_OPEN_DAY else []
    return [m for m in (*months, current) if m >= FIRST and window(m, today)[0] < window(m, today)[1]]


def requested(month, today):
    """A month chosen by hand must belong to the archive and have at least one complete day."""
    start, end = window(month, today)
    if month < FIRST or not start < end:
        raise ValueError(f"The archive has no complete day of {month}")
    return [month]


def artifact(month, country, source):
    return f"territorial-{'dec01-18' if month == FIRST else month}-{country}-{source}"


def next_tag(month, releases):
    """Tag of the draft to fill. A finished release, with its manifest, is never written again."""
    finished = {tag for tag, _, has_manifest in releases if has_manifest}
    number, tag = 1, f"data-{month}"
    while tag in finished:
        number += 1
        tag = f"data-{month}-r{number}"
    return tag


def ready_tag(month, releases):
    """Tag of the last finished draft of the month, the one that can be published."""
    tags = [f"data-{month}"] + [f"data-{month}-r{n}" for n in range(2, len(releases) + 2)]
    ready = [tag for tag in tags if (tag, True, True) in releases]
    if not ready:
        raise ValueError(f"There is no complete draft of {month} to publish")
    return ready[-1]


def sha256(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def close(path, month, country, source, geometries, folder):
    """Verify the SQL of a partition, compress it and prove that the copy returns the same bytes."""
    from central_sql_inventory import inventory
    path, folder = Path(path), Path(folder)
    report = inventory(path, source, geometries)
    first, last = (int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
                   for d in (month_start(month), month_start(following(month))))
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        outside = db.execute("""SELECT count(*) FROM acquisition WHERE stamp IS NOT NULL
            AND (CAST(stamp AS REAL)<? OR CAST(stamp AS REAL)>=?)""", (first, last)).fetchone()[0]
    with path.open("rb") as stream:
        original = sha256(stream)
    folder.mkdir(parents=True, exist_ok=True)
    packed = folder / f"{country}-{source}.sqlite.xz"
    with packed.open("wb") as out:
        subprocess.run(["xz", "-T0", "-1", "-c", str(path)], stdout=out, check=True)
    with lzma.open(packed) as stream:
        if sha256(stream) != original:
            raise ValueError(f"The compressed copy of {path.name} does not return the same SQL")
    if packed.stat().st_size >= ASSET_LIMIT:
        raise ValueError(f"{packed.name} is larger than the 2 GiB that a release accepts")
    with packed.open("rb") as stream:
        row = {"file": packed.name, "month": month, "country": country, "source": source,
               "sha256": sha256(stream), "bytes": packed.stat().st_size,
               "sqlite_sha256": original, "sqlite_bytes": path.stat().st_size,
               "acquisitions": report["acquisitions"], "acquisitions_outside_the_month": outside,
               "first_acquisition_utc": report["first_stored_acquisition_utc"], "last_acquisition_utc": report["last_stored_acquisition_utc"],
               "observations": report["observations"], "valid_observations": report["valid_observations"],
               "completed_bands": report["completed_bands"],
               "failed_bands": sum(r["bands"] for r in report["progress"] if r["status"] == "error"),
               "territories": report["territories"]}
    (folder / f"{country}-{source}.json").write_text(json.dumps(row, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return row


def assemble(rows, month, sources, assets, today):
    """Manifest of the month. Fails when a partition is missing or an uploaded file is not the verified one."""
    expected = {(c, s) for c in COUNTRIES for s in sources}
    found = {(r["country"], r["source"]): r for r in rows}
    if set(found) != expected or len(rows) != len(expected) or {r["month"] for r in rows} != {month}:
        raise ValueError(f"Partitions missing, repeated or of another month: {sorted(expected ^ set(found))}")
    for row in rows:
        size, digest = assets.get(row["file"], (None, None))
        if size != row["bytes"] or digest not in (None, "sha256:" + row["sha256"]):
            raise ValueError("The uploaded file differs from the verified one: " + row["file"])
    return {"month": month, "closed": today >= month_start(following(month)), "created": today.isoformat(),
            "observations": sum(r["observations"] for r in rows), "valid_observations": sum(r["valid_observations"] for r in rows),
            "failed_bands": sum(r["failed_bands"] for r in rows), "bytes": sum(r["bytes"] for r in rows),
            "coverage": "stored SQL only; provider completeness not established",
            "partitions": [found[key] for key in sorted(found)]}


def notes(manifest):
    year = manifest["month"][:4]
    return f"""Native satellite values of the DeltaX territories, {manifest['month']}{'' if manifest['closed'] else ' (month still open)'}.

- {manifest['valid_observations']:,} valid values of {manifest['observations']:,} in {len(manifest['partitions'])} SQL files; {manifest['failed_bands']:,} bands could not be read.
- Each file is a SQLite database compressed with xz (7-Zip and Python open it). `manifest.json` has its SHA-256, dates and counts.
- Only what the archive stores is described: it does not prove that a provider has no other images.

Contains modified Copernicus Sentinel data {year}. Other sources: NASA, USGS, NOAA, ECMWF/Copernicus Climate Change Service, JAXA, UCSB Climate Hazards Center and Google Dynamic World. Each product keeps its own licence.
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("months", "partition", "tag", "close", "manifest"):
        s = sub.add_parser(name)
        s.add_argument("--month", required=name in ("partition", "close", "manifest"), help="YYYY-MM")
        if name in ("partition", "close"):
            s.add_argument("--country", choices=COUNTRIES, required=True)
            s.add_argument("--source", required=True)
        if name == "tag":
            s.add_argument("--releases", type=Path, required=True, help="Lines with the tag, true for a draft and true when it has a manifest")
            s.add_argument("--publish", action="store_true", help="Tag of the complete draft to publish, instead of the one to fill")
        if name == "close":
            s.add_argument("--sqlite", type=Path, required=True)
            s.add_argument("--master-dir", default="mrv/engine")
        if name == "manifest":
            s.add_argument("--assets", type=Path, required=True, help="Lines with the name, size and digest of each uploaded file")
        if name in ("close", "manifest"):
            s.add_argument("--folder", type=Path, required=True)
    a = p.parse_args()
    today = today_in_chile()
    if a.action == "months":
        print("months=" + json.dumps(requested(a.month, today) if a.month else open_months(today)))
    elif a.action == "partition":
        start, end = window(requested(a.month, today)[0], today)
        print(f"name={artifact(a.month, a.country, a.source)}\nstart={start}\nend={end}\nfirst={str(a.month == FIRST).lower()}")
    elif a.action == "tag":
        month = requested(a.month or previous(today.strftime("%Y-%m")), today)[0]
        rows = [(tag, draft == "true", finished == "true") for tag, draft, finished in
                (line.split("\t") for line in a.releases.read_text(encoding="utf-8").splitlines() if line)]
        print(f"month={month}\ntag={(ready_tag if a.publish else next_tag)(month, rows)}")
    elif a.action == "close":
        from territorial_date_download import territories
        print(json.dumps(close(a.sqlite, a.month, a.country, a.source, territories(a.country, a.master_dir), a.folder)))
    else:
        import panama_numeric as engine
        rows = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(a.folder.rglob("*.json"))]
        assets = {n: (int(size), digest or None) for n, size, digest in
                  (line.split("\t") for line in a.assets.read_text(encoding="utf-8").splitlines() if line)}
        manifest = assemble(rows, a.month, [s[0] for s in engine.SOURCES if s[1] == "C"], assets, today)
        Path("manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        Path("notes.md").write_text(notes(manifest), encoding="utf-8")
        print(notes(manifest))


if __name__ == "__main__":
    main()
