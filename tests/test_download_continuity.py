"""Continuity of the territorial download: preserved copies, end of the daily quota and workflow links.

No provider access.
"""
import gzip
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ee
import pytest
import yaml
from shapely.geometry import box, mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilots"))
import merge_preserved_archive as keep
import panama_numeric as engine

WORKFLOWS = ROOT / ".github" / "workflows"
SOURCE = "s2_l2"
GEOM = json.dumps(mapping(box(0, 0, 1, 1)))


def build(path, bands, geometry=GEOM):
    """bands: {(asset, band): (status, value)}"""
    with closing(engine.db_open(path)) as db:
        db.execute("INSERT INTO territory VALUES('PA-X',?)", (geometry,))
        for (asset, band), (status, value) in bands.items():
            db.execute("INSERT OR IGNORE INTO acquisition VALUES(?,?,'1','C','t','{}')", (SOURCE, asset))
            if status == "done":
                db.execute("INSERT OR IGNORE INTO grid VALUES(?,'EPSG:4326','[1,0,0,0,1,0]')", ("g-" + band,))
                db.execute("INSERT INTO variable VALUES(?,?,?,?,'int16')", (SOURCE, asset, band, "g-" + band))
                db.execute("INSERT INTO observation VALUES('PA-X',?,?,?,?,0,0,?,1)", (SOURCE, asset, band, "g-" + band, value))
            db.execute("INSERT INTO progress VALUES('PA-X',?,?,?,?,1,1,NULL)", (SOURCE, asset, band, status))
        db.commit()


def table(path, name):
    with closing(sqlite3.connect(path)) as db:
        return sorted(db.execute("SELECT * FROM " + name).fetchall(), key=repr)


def preserve(root, database, name="PA-s2_l2.sqlite"):
    sha = hashlib.sha256(database.read_bytes()).hexdigest()
    folder = root / sha
    folder.mkdir(parents=True)
    (folder / "native.sqlite.gz").write_bytes(gzip.compress(database.read_bytes()))
    (folder / "manifest.json").write_text(json.dumps({"original_name": name, "sha256": sha}))
    return folder


def run_merge(working, archives):
    with mock.patch.object(sys, "argv", ["merge", "--working", str(working), "--archives", str(archives)]):
        keep.main()


def test_only_missing_complete_bands_are_added(tmp_path):
    working, extra = tmp_path / "PA-s2_l2.sqlite", tmp_path / "extra.sqlite"
    build(working, {("a", "red"): ("done", 1), ("a", "nir"): ("error", None)})
    build(extra, {("a", "red"): ("done", 9), ("a", "nir"): ("done", 2), ("b", "swir"): ("done", 3), ("b", "qa"): ("error", None)})
    preserve(tmp_path / "keep", extra)
    run_merge(working, tmp_path / "keep")
    assert [(r[2], r[3], r[7]) for r in table(working, "observation")] == [("a", "nir", 2), ("a", "red", 1), ("b", "swir", 3)]
    assert {(r[2], r[3], r[4]) for r in table(working, "progress")} == {("a", "red", "done"), ("a", "nir", "done"), ("b", "swir", "done")}
    assert {r[0] for r in table(working, "grid")} == {"g-red", "g-nir", "g-swir"}
    before = [table(working, t) for t in ("observation", "progress", "variable", "grid", "acquisition")]
    run_merge(working, tmp_path / "keep")
    assert before == [table(working, t) for t in ("observation", "progress", "variable", "grid", "acquisition")]


def test_preserved_copy_is_the_base_when_no_artifact_remains(tmp_path):
    working, extra = tmp_path / "PA-s2_l2.sqlite", tmp_path / "extra.sqlite"
    build(extra, {("a", "red"): ("done", 9)})
    preserve(tmp_path / "keep", extra)
    run_merge(working, tmp_path / "keep")
    assert working.read_bytes() == extra.read_bytes()


def test_without_any_copy_nothing_is_created(tmp_path):
    working, extra = tmp_path / "PA-s2_l2.sqlite", tmp_path / "extra.sqlite"
    build(extra, {("a", "red"): ("done", 9)})
    preserve(tmp_path / "keep", extra, "SV-s2_l2.sqlite")
    with pytest.raises(SystemExit, match="no automatic initialization"):
        run_merge(working, tmp_path / "keep")
    assert not working.exists()


def test_another_geometry_or_altered_copy_is_not_used(tmp_path):
    working, extra = tmp_path / "PA-s2_l2.sqlite", tmp_path / "extra.sqlite"
    build(working, {("a", "red"): ("done", 1)})
    build(extra, {("b", "red"): ("done", 9)}, json.dumps(mapping(box(0, 0, 2, 2))))
    folder = preserve(tmp_path / "keep", extra)
    before = working.read_bytes()
    run_merge(working, tmp_path / "keep")
    assert working.read_bytes() == before
    (folder / "native.sqlite.gz").write_bytes(gzip.compress(b"altered"))
    with pytest.raises(ValueError, match="Hash mismatch"):
        run_merge(working, tmp_path / "keep")
    assert working.read_bytes() == before


def extractor_exit(tmp_path, error, earlier=0):
    """Exit code of a run whose catalog request fails with the given error."""
    if earlier:
        error.other_failures = earlier
    args = SimpleNamespace(source="chirps", start="2026-12-01", end="2026-12-02", output=str(tmp_path / "x.sqlite"))
    with mock.patch.object(engine, "ee") as fake, mock.patch.object(engine, "geometry", lambda: {"PA-X": box(0, 0, 1, 1)}), \
            mock.patch.object(engine.google.auth, "default", return_value=(mock.Mock(), None)), \
            mock.patch.dict(os.environ, {"GEE_PROJECT_ID": "test"}):
        fake.ImageCollection.side_effect = error
        fake.EEException = ee.EEException
        with pytest.raises(SystemExit) as end:
            engine.run(args)
    return end.value.code


def test_end_of_quota_is_distinguished_from_a_failure(tmp_path):
    quota = "Quota exceeded: daily_eecu_usage_time"
    assert extractor_exit(tmp_path, ee.EEException(quota)) == engine.QUOTA_EXIT == 75
    assert extractor_exit(tmp_path, ee.EEException("Too many concurrent aggregations")) == 1
    assert extractor_exit(tmp_path, ee.EEException(quota), earlier=1) == 1


def download_job():
    text = (WORKFLOWS / "territorial-download-20261201-18.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["jobs"]["gee"]


@pytest.mark.parametrize("code,result,marked", [(0, 0, False), (75, 0, True), (1, 1, False)])
def test_download_step_reports_the_end_of_quota(tmp_path, code, result, marked):
    step = next(s for s in download_job()["steps"] if s.get("id") == "acquire")
    fake = tmp_path / "python"
    fake.write_text(f"#!/bin/sh\necho working\nexit {code}\n")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(tmp_path / "out"),
           "START": "2026-12-01", "LAST": "", "COUNTRY": "PA", "SOURCE": SOURCE}
    done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert done.returncode == result, done.stderr
    assert ((tmp_path / "out").exists() and "quota=exhausted" in (tmp_path / "out").read_text()) == marked
    assert (tmp_path / "quota.txt").exists() == marked


def test_every_source_is_requested_once_and_one_at_a_time():
    strategy = download_job()["strategy"]
    sources = strategy["matrix"]["source"]
    assert strategy["max-parallel"] == 1
    assert sorted(sources) == sorted(s[0] for s in engine.SOURCES if s[1] == "C" and s[0] in sources)
    assert len(sources) == len(set(sources)) == 29
    assert all(s.startswith("s5_") for s in sources[-9:])


def test_workflows_wait_for_names_that_exist():
    flows = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in WORKFLOWS.glob("*.yml")}
    names = {f.get("name") for f in flows.values()}
    for file, flow in flows.items():
        events = flow.get("on", flow.get(True))
        waits = (events.get("workflow_run") or {}).get("workflows", []) if isinstance(events, dict) else []
        assert set(waits) <= names, file
