"""One archive for each month: open months, restoration, verified copy and release. No provider access."""
import json
import lzma
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
import yaml
from shapely.geometry import box, mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilots"))
import monthly_archive as archive
import panama_numeric as engine

FLOW = {n: yaml.safe_load((ROOT / ".github/workflows" / f"{n}.yml").read_text(encoding="utf-8"))
        for n in ("territorial-download-20261201-18", "monthly-archive")}
DOWNLOAD, SAVE = FLOW["territorial-download-20261201-18"], FLOW["monthly-archive"]
SOURCES = [s[0] for s in engine.SOURCES if s[1] == "C"]
SHAPES = {"PA-X": box(0, 0, 1, 1)}


@pytest.mark.parametrize("day,months", [
    ("2026-12-28", ["2026-12"]), ("2027-01-01", ["2026-12"]), ("2027-01-02", ["2026-12", "2027-01"]),
    ("2027-01-26", ["2026-12", "2027-01"]), ("2027-01-28", ["2027-01"]), ("2027-02-01", ["2027-01"]), ("2028-02-29", ["2028-02"])])
def test_previous_month_stays_open_until_it_is_closed(day, months):
    assert archive.open_months(date.fromisoformat(day)) == months


def test_window_never_leaves_the_month_nor_includes_today():
    d = date.fromisoformat
    assert archive.window("2026-12", d("2026-12-28")) == (d("2026-12-01"), d("2026-12-28"))
    assert archive.window("2026-12", d("2027-01-15")) == (d("2026-12-01"), d("2027-01-01"))
    assert archive.requested("2026-12", d("2027-06-01")) == ["2026-12"]
    for month in ("2026-11", "2027-01", "2027-13", "12-2026"):
        with pytest.raises(ValueError):
            archive.requested(month, d("2027-01-01"))


def test_december_keeps_the_name_of_its_copies():
    assert archive.artifact("2026-12", "SV", "s2_l2") == "territorial-dec01-18-SV-s2_l2"
    assert archive.artifact("2027-01", "SV", "s2_l2") == "territorial-2027-01-SV-s2_l2"


def test_a_finished_release_is_never_filled_again_and_only_a_finished_draft_is_published():
    draft, public, unfinished = ("data-2026-12", True, True), ("data-2026-12", False, True), ("data-2026-12", True, False)
    assert archive.next_tag("2026-12", []) == archive.next_tag("2026-12", [unfinished]) == "data-2026-12"
    assert archive.next_tag("2026-12", [draft]) == archive.next_tag("2026-12", [public]) == "data-2026-12-r2"
    assert archive.ready_tag("2026-12", [draft]) == "data-2026-12"
    assert archive.ready_tag("2026-12", [("data-2026-12-r2", True, True), public]) == "data-2026-12-r2"
    for releases in ([], [public], [unfinished], [("data-2027-01", True, True)]):
        with pytest.raises(ValueError):
            archive.ready_tag("2026-12", releases)


def partition(path, source="s2_l2", stamp="1798000000000"):
    with closing(engine.db_open(path)) as db:
        db.execute("INSERT INTO territory VALUES('PA-X',?)", (json.dumps(mapping(SHAPES["PA-X"])),))
        db.execute("INSERT INTO acquisition VALUES(?,'a',?,'C','t','{}')", (source, stamp))
        db.execute("INSERT INTO grid VALUES('g','EPSG:4326','[1,0,0,0,1,0]')")
        db.execute("INSERT INTO variable VALUES(?,'a','red','g','int16')", (source,))
        db.executemany("INSERT INTO observation VALUES('PA-X',?,'a','red','g',?,0,?,?)", [(source, 0, 5, 1), (source, 1, None, 0)])
        db.execute("INSERT INTO progress VALUES('PA-X',?,'a','red','done',2,1,NULL)", (source,))
        db.execute("INSERT INTO progress VALUES('PA-X',?,'a','nir','error',NULL,NULL,'x')", (source,))
        db.commit()
    return path


def test_closed_copy_returns_the_same_sql(tmp_path):
    path = partition(tmp_path / "PA-s2_l2.sqlite")
    before = path.read_bytes()
    row = archive.close(path, "2026-12", "PA", "s2_l2", SHAPES, tmp_path / "closed")
    assert path.read_bytes() == before == lzma.decompress((tmp_path / "closed" / row["file"]).read_bytes())
    assert (row["observations"], row["valid_observations"], row["failed_bands"], row["acquisitions_outside_the_month"]) == (2, 1, 1, 0)
    assert json.loads((tmp_path / "closed/PA-s2_l2.json").read_text()) == row
    assert archive.close(path, "2027-01", "PA", "s2_l2", SHAPES, tmp_path / "other")["acquisitions_outside_the_month"] == 1


def test_inconsistent_or_altered_sql_is_not_closed(tmp_path, monkeypatch):
    path = partition(tmp_path / "PA-s2_l2.sqlite")
    with pytest.raises(Exception, match="differs from master"):
        archive.close(path, "2026-12", "PA", "s2_l2", {"PA-X": box(0, 0, 2, 2)}, tmp_path / "closed")
    monkeypatch.setattr(archive.subprocess, "run", lambda command, stdout, check: stdout.write(lzma.compress(b"other")))
    with pytest.raises(ValueError, match="does not return the same SQL"):
        archive.close(path, "2026-12", "PA", "s2_l2", SHAPES, tmp_path / "closed")


def rows():
    return [{"file": f"{c}-{s}.sqlite.xz", "month": "2026-12", "country": c, "source": s, "sha256": "ab", "bytes": 3,
             "observations": 2, "valid_observations": 1, "failed_bands": 0} for c in archive.COUNTRIES for s in SOURCES]


def test_release_is_complete_only_with_every_verified_file():
    good = {r["file"]: (3, "sha256:ab") for r in rows()}
    manifest = archive.assemble(rows(), "2026-12", SOURCES, good, date(2027, 1, 28))
    assert (len(manifest["partitions"]), manifest["observations"], manifest["closed"]) == (58, 116, True)
    assert "2026-12." in archive.notes(manifest)
    assert not archive.assemble(rows(), "2026-12", SOURCES, good, date(2026, 12, 28))["closed"]
    name = rows()[0]["file"]
    for case, assets in ((rows()[1:], good), (rows() + rows()[:1], good), (rows(), {**good, name: (4, None)}),
                         (rows(), {**good, name: (3, "sha256:cd")}), (rows(), {k: v for k, v in good.items() if k != name})):
        with pytest.raises(ValueError):
            archive.assemble(case, "2026-12", SOURCES, assets, date(2027, 1, 28))


def shell(step, folder, env, **commands):
    for name, body in commands.items():
        (folder / name).write_text("#!/bin/bash\n" + body + "\n")
        (folder / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(folder / "out"), "GITHUB_REPOSITORY": "o/r", **env}
    return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]], cwd=folder, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("listed,first,code,used,new", [
    ("false\t2027-01-02T00:00:00Z\t7\nfalse\t2027-01-05T00:00:00Z\t9\ntrue\t2027-01-09T00:00:00Z\t8", "false", 0, "9", False),
    ("", "false", 0, None, True),                                   # The month begins
    ("true\t2027-01-05T00:00:00Z\t9", "false", 1, None, False),       # Expired: never replaced by an empty archive
    ("", "true", 0, None, False)])                                  # December always continues from the preserved copies
def test_restoration_uses_the_last_copy_and_never_hides_a_lost_one(tmp_path, listed, first, code, used, new):
    step = next(s for s in DOWNLOAD["jobs"]["gee"]["steps"] if s.get("id") == "restore")
    (tmp_path / "list").write_text(listed + ("\n" if listed else ""))
    done = shell(step, tmp_path, {"NAME": "n", "FIRST": first, "COUNTRY": "PA", "SOURCE": "s2_l2"},
                 gh='case "$*" in *--paginate*) cat list;; *) echo "$2";; esac', unzip="cat prior/archive.zip", python='echo "$@" > merged')
    assert done.returncode == code, done.stderr
    path = tmp_path / "data/PA-s2_l2.sqlite"
    assert (path.read_text().split("/")[-2] if path.exists() else None) == used
    assert ((tmp_path / "out").exists() and "new=true" in (tmp_path / "out").read_text()) == new
    assert (tmp_path / "merged").exists() == (first == "true")


def test_a_failed_listing_stops_the_restoration(tmp_path):
    step = next(s for s in DOWNLOAD["jobs"]["gee"]["steps"] if s.get("id") == "restore")
    done = shell(step, tmp_path, {"NAME": "n", "FIRST": "false", "COUNTRY": "PA", "SOURCE": "s2_l2"}, gh="exit 1")
    assert done.returncode and not (tmp_path / "out").exists()


def test_both_workflows_have_the_same_partitions():
    a, b = DOWNLOAD["jobs"]["gee"]["strategy"]["matrix"], SAVE["jobs"]["partition"]["strategy"]["matrix"]
    assert a["source"] == b["source"] and a["country"] == b["country"] and sorted(a["source"]) == sorted(SOURCES)
    assert 2 * len(a["source"]) * len(a["country"]) <= 256
    assert list(a)[0] == "month"


def test_nothing_is_published_without_being_asked():
    jobs = SAVE["jobs"]
    assert "inputs.publish" in jobs["publish"]["if"] and "!inputs.publish" in jobs["draft"]["if"]
    text = {name: json.dumps(job) for name, job in jobs.items()}
    assert [name for name in text if "--draft=false" in text[name]] == ["publish"]
    assert "--draft " in text["draft"]
    for step in jobs["partition"]["steps"]:
        assert "auth" not in step.get("uses", "")


def test_new_archive_is_only_created_when_it_is_asked(tmp_path, monkeypatch):
    import territorial_date_download as download
    monkeypatch.setattr(download, "territories", lambda country, folder: SHAPES)
    path = tmp_path / "PA-chirps.sqlite"
    base = ["x", "--country", "PA", "--source", "chirps", "--start", "2026-12-01", "--end", "2026-12-02", "--output", str(path), "--inventory-only"]
    monkeypatch.setattr(sys, "argv", base)
    with pytest.raises(SystemExit):
        download.main()
    monkeypatch.setattr(sys, "argv", base + ["--initialize-empty"])
    download.main()
    assert not path.exists()
