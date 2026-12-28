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
from gee_quota import tag_check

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


class Grid:
    """10 m grid of 100 x 100 pixels whose image occupies columns and rows 0 to 99."""
    CRS, A = "EPSG:32616", (10.0, 0.0, 300000.0, 0.0, -10.0, 1500000.0)
    META = {"id": "red", "crs": CRS, "crs_transform": list(A), "dimensions": [100, 100]}

    @classmethod
    def at(cls, col, row, size=3):
        from pyproj import Transformer
        from shapely.ops import transform
        x, y = cls.A[2] + 10 * col, cls.A[5] - 10 * row
        back = Transformer.from_crs(cls.CRS, "EPSG:4326", always_xy=True).transform
        return transform(back, box(x + 1, y - 10 * size + 1, x + 10 * size - 1, y - 1))


def test_territory_is_outside_only_when_no_pixel_touches_it():
    grid = (Grid.CRS, Grid.A)
    window = engine.image_window(Grid.META, grid)
    assert window == (0, 0, 100, 100)
    for col, row, outside in ((50, 50, False), (-2, 50, False), (99, 99, False), (100, 50, True), (-3, 50, True), (50, 100, True), (50, -3, True)):
        assert engine.outside_image(Grid.at(col, row), grid, window) is outside, (col, row)
    assert engine.image_window({**Grid.META, "origin": [40, 0]}, grid) == (40, 0, 140, 100)
    for unproved in ({}, {**Grid.META, "dimensions": None}, {**Grid.META, "crs": "EPSG:32617"}, {**Grid.META, "crs_transform": [20, 0, 300000, 0, -20, 1500000]}):
        assert engine.image_window(unproved, grid) is None
        assert not engine.outside_image(Grid.at(500, 500), grid, None)


def test_outside_territory_is_complete_without_any_request(tmp_path):
    from central_sql_inventory import inventory
    path, geoms = tmp_path / "x.sqlite", {"SV-IN": Grid.at(50, 50), "SV-OUT": Grid.at(500, 50)}
    asked = []

    def fetch(db, tid, geom, source, asset, im, bands, grid):
        asked.append(tid)
        db.execute("INSERT OR IGNORE INTO grid VALUES('g',?,?)", (grid[0], json.dumps(grid[1])))
        db.execute("INSERT INTO variable VALUES(?,?,'red','g','uint16')", (source, asset))
        db.execute("INSERT INTO observation VALUES(?,?,?,'red','g',50,50,7,1)", (tid, source, asset))
        return {"red": (1, 1)}

    with closing(engine.db_open(path)) as db, mock.patch.object(engine, "workload_tag"), \
            mock.patch.object(engine, "native_grid", return_value=(Grid.CRS, Grid.A)), mock.patch.object(engine, "fetch_bands", fetch):
        db.executemany("INSERT INTO territory VALUES(?,?)", [(k, json.dumps(mapping(g))) for k, g in geoms.items()])
        db.execute("INSERT INTO acquisition VALUES(?,'a','1','C','t','{}')", (SOURCE,))
        for _ in range(2):
            assert engine.extract_asset(db, geoms, SOURCE, "a", None, ["red"], {"red": Grid.META}) == 0
    assert asked == ["SV-IN"]
    found = {r["territory"]: (r["status"], r["expected"], r["valid"]) for r in inventory(path, SOURCE, geoms)["progress"]}
    assert found == {"SV-IN": ("done", 1, 1), "SV-OUT": ("done", 0, 0)}


def test_earth_engine_accepts_the_tag_of_every_request():
    # The validation of the library itself, without mocks: it rejected the capitals of the territories.
    try:
        for source in (s[0] for s in engine.SOURCES):
            for target in ("catalog", "metadata", "projection", "SV-01", "PA-ANCON-01", "PA-BIOMUSEO-01", "PA-" + "X" * 80):
                engine.workload_tag(source, target)
                assert ee.data.getWorkloadTag().startswith("deltax-ee-" + source)
        for operation, territory in (("pixels", "PA-ANCON-01"), ("catalog", "SV-01"), ("catalog", "X" * 80)):
            assert ee.data.getWorkloadTag() != tag_check(ee, territory, operation) == ee.data.getWorkloadTag()
    finally:
        ee.data.resetWorkloadTag(True)


def paused_run(tmp_path, stop, error=None):
    """Run two images of two bands on two grids; the limits stop the run before the given group."""
    path, asked = tmp_path / "PA-s2_l2.sqlite", []
    crs, coarse = Grid.CRS, (20.0, 0.0, 300000.0, 0.0, -20.0, 1500000.0)
    bands = [{**Grid.META, "id": "red"}, {**Grid.META, "id": "swir", "crs_transform": list(coarse)}]

    def fetch(db, tid, geom, source, asset, im, group, grid):
        asked.append((asset, *group))
        if error and len(asked) == 1:
            raise ValueError(error)
        db.execute("INSERT OR IGNORE INTO grid VALUES('g',?,?)", (grid[0], json.dumps(grid[1])))
        db.execute("INSERT INTO variable VALUES(?,?,?,'g','uint16')", (source, asset, group[0]))
        db.execute("INSERT INTO observation VALUES(?,?,?,?,'g',50,50,7,1)", (tid, source, asset, group[0]))
        return {group[0]: (1, 1)}

    def check(self):
        if stop is not None and len(asked) >= stop:
            raise engine.Paused("disk")

    grids = {"red": (crs, Grid.A), "swir": (crs, coarse)}
    args = SimpleNamespace(source=SOURCE, start="2026-12-01", end="2026-12-03", output=str(path))
    with mock.patch.object(engine, "ee") as fake, mock.patch.object(engine, "geometry", lambda: {"PA-X": Grid.at(50, 50)}), \
            mock.patch.object(engine.google.auth, "default", return_value=(mock.Mock(), None)), \
            mock.patch.object(engine, "native_grid", lambda im, band: grids[band]), mock.patch.object(engine, "fetch_bands", fetch), \
            mock.patch.object(engine.Limits, "check", check), mock.patch.dict(os.environ, {"GEE_PROJECT_ID": "test"}):
        fake.EEException = ee.EEException
        found = fake.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value.sort.return_value
        found.size.return_value.getInfo.return_value = 2
        found.aggregate_array.return_value.getInfo.return_value = ["b", "a"]
        fake.Image.side_effect = lambda name: mock.Mock(getInfo=lambda: {"id": name, "bands": bands})
        try:
            engine.run(args)
            code = 0
        except SystemExit as end:
            code = end.code
    return path, code, asked


def test_paused_download_is_valid_and_continues_where_it_stopped(tmp_path):
    from central_sql_inventory import inventory
    path, code, first = paused_run(tmp_path, stop=3)
    assert (code, len(first)) == (engine.PAUSE_EXIT, 3)
    report = inventory(path, SOURCE)
    assert (report["completed_bands"], report["observations"]) == (3, 3)
    assert {r["status"] for r in report["progress"]} == {"done"}
    path, code, second = paused_run(tmp_path, stop=None)
    assert code == 0 and len(second) == 1 and not set(first) & set(second)
    assert inventory(path, SOURCE)["completed_bands"] == 4


def test_pause_does_not_hide_an_earlier_failure(tmp_path):
    assert paused_run(tmp_path, stop=2, error="broken")[1] == 1


def test_limits_measure_time_and_disk(tmp_path):
    path = tmp_path / "x.sqlite"
    engine.Limits(path).check()
    engine.Limits(path, 60, 0).check()
    with pytest.raises(engine.Paused, match="time"):
        engine.Limits(path, 0).check()
    with pytest.raises(engine.Paused, match="disk"):
        engine.Limits(path, 60, 1e9).check()


def test_time_limit_counts_from_the_start_of_the_job(tmp_path, monkeypatch):
    import time
    import territorial_date_download as download
    seen, path = [], tmp_path / "x.sqlite"
    monkeypatch.setattr(download, "territories", lambda country, folder: {"PA-X": box(0, 0, 1, 1)})
    monkeypatch.setattr(download.engine, "run", lambda args: seen.append(args.max_seconds))
    monkeypatch.setattr(download.engine, "geometry", None)
    started = int(time.time()) - 3000  # Restoring and checking the SQL took 50 minutes
    for extra in ([], ["--until", str(started + 17100)]):
        monkeypatch.setattr(sys, "argv", ["x", "--country", "PA", "--source", "chirps", "--start", "2026-12-01", "--end", "2026-12-02",
                                          "--output", str(path), "--initialize-empty", *extra])
        download.main()
    assert seen[0] is None and seen[1] == pytest.approx(14100, abs=5)
    assert download_job()["steps"][0]["id"] == "quota" and "started=" in download_job()["steps"][0]["run"]


def test_unchanged_sql_is_checked_only_once(tmp_path, monkeypatch, capsys):
    import territorial_date_download as download
    path, note, checks, runs = tmp_path / "PA-s2_l2.sqlite", tmp_path / "checked.json", [], []
    shapes = {"PA-X": box(0, 0, 1, 1)}
    build(path, {("a", "red"): ("done", 1)})
    real = download.inventory
    monkeypatch.setattr(download, "inventory", lambda *args: checks.append(1) or real(*args))
    monkeypatch.setattr(download, "territories", lambda country, folder: shapes)
    monkeypatch.setattr(download.engine, "run", lambda args: runs.append(1))
    monkeypatch.setattr(download.engine, "geometry", None)

    def call(*extra, source=SOURCE):
        checks.clear()
        monkeypatch.setattr(sys, "argv", ["x", "--country", "PA", "--source", source, "--start", "2026-12-01", "--end", "2026-12-02",
                                          "--output", str(path), *extra])
        download.main()
        return len(checks)

    assert call() == 1  # Without a receipt it is always checked
    assert call("--inventory-only", "--receipt", str(note)) == 1
    before = path.read_bytes()
    assert call("--receipt", str(note)) == 0 and "SQL_ALREADY_CHECKED" in capsys.readouterr().out
    assert call("--inventory-only", "--receipt", str(note)) == 1  # The check itself is never skipped
    shapes["PA-X"] = box(0, 0, 2, 2)  # The master changed: the check runs and rejects the file
    with pytest.raises(SystemExit):
        call("--receipt", str(note))
    shapes["PA-X"] = box(0, 0, 1, 1)
    note.write_text("{")
    assert call("--receipt", str(note)) == 1
    call("--inventory-only", "--receipt", str(note))
    os.utime(path, ns=(1, 1))
    assert call("--receipt", str(note)) == 1  # Touched after the check
    path.unlink()
    path.write_bytes(before)
    call("--inventory-only", "--receipt", str(note))
    path.write_bytes(before[:-1] + b"x")
    try:
        call("--receipt", str(note))
    except SystemExit:
        pass
    assert checks == [1]


def test_a_rejected_sql_leaves_no_receipt(tmp_path, monkeypatch):
    import territorial_date_download as download
    path, note = tmp_path / "PA-s2_l2.sqlite", tmp_path / "checked.json"
    build(path, {("a", "red"): ("done", 1)})
    monkeypatch.setattr(download, "territories", lambda country, folder: {"PA-X": box(0, 0, 2, 2)})
    monkeypatch.setattr(sys, "argv", ["x", "--country", "PA", "--source", SOURCE, "--start", "2026-12-01", "--end", "2026-12-02",
                                      "--output", str(path), "--inventory-only", "--receipt", str(note)])
    with pytest.raises(SystemExit):
        download.main()
    assert not note.exists()


def test_check_and_download_share_the_receipt():
    commands = [s["run"] for s in download_job()["steps"] if "territorial_date_download.py" in s.get("run", "")]
    assert len(commands) == 2 and all("--receipt checked.json" in c for c in commands)
    assert ["--inventory-only" in c for c in commands] == [True, False]


def test_download_stops_before_the_limit_of_github():
    job = download_job()
    seconds = next(s for s in job["steps"] if s.get("id") == "acquire")["env"]["MAX_SECONDS"]
    assert seconds + 3600 < 60 * job.get("timeout-minutes", 360)


def test_modis_grid_is_located_and_requested_by_its_code():
    from affine import Affine
    # Tile h09v07 of 1 km: 10 to 20 degrees north; El Salvador is inside and Panama is south of it.
    size = 1111950.5196666666 / 1200
    grid = ("SR-ORG:6974", (size, 0.0, -10007554.677, 0.0, -size, 2223901.039333))
    window = engine.image_window({"crs": grid[0], "crs_transform": list(grid[1]), "dimensions": [1200, 1200]}, grid)
    assert not engine.outside_image(box(-88.51, 13.49, -88.49, 13.51), grid, window)
    assert engine.outside_image(box(-79.56, 8.94, -79.54, 8.96), grid, window)
    x, y = Affine(*grid[1]) * (0, 1200)
    assert engine.to_native(grid[0])(0, 10)[1] == pytest.approx(y, abs=1)
    assert engine.request_crs("SR-ORG:6974") == {"crsCode": "SR-ORG:6974"}
    assert engine.request_crs("EPSG:32616") == {"crsCode": "EPSG:32616"}
    assert engine.request_crs('PROJCS["x"]') == {"crsWkt": 'PROJCS["x"]'}


def test_images_are_requested_by_identifier(tmp_path):
    seen, args = [], SimpleNamespace(source="chirps", start="2026-12-01", end="2026-12-03", output=str(tmp_path / "x.sqlite"))
    with mock.patch.object(engine, "ee") as fake, mock.patch.object(engine, "geometry", lambda: {"PA-X": box(0, 0, 1, 1)}), \
            mock.patch.object(engine.google.auth, "default", return_value=(mock.Mock(), None)), \
            mock.patch.object(engine, "extract_asset", lambda db, geoms, source, asset, im, bands, metadata, limits, layouts: seen.append((asset, bands, list(metadata))) or 0), \
            mock.patch.dict(os.environ, {"GEE_PROJECT_ID": "test"}):
        found = fake.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value.sort.return_value
        found.size.return_value.getInfo.return_value = 2
        found.aggregate_array.return_value.getInfo.return_value = ["20261202", "20261201"]
        fake.Image.side_effect = lambda name: mock.Mock(getInfo=lambda: {"id": name, "bands": [{"id": "precipitation"}]})
        engine.run(args)
    assert seen == [(f"UCSB-CHG/CHIRPS/DAILY/{day}", ["precipitation"], ["precipitation"]) for day in ("20261202", "20261201")]


@pytest.mark.parametrize("cron,day,expected", [("0 11 * * *", "26", "true"), ("0 11 * * *", "27", "false"), ("", "27", "true")])
def test_daily_download_leaves_the_27th_to_the_check(tmp_path, cron, day, expected):
    flow = yaml.safe_load((WORKFLOWS / "territorial-download-20261201-18.yml").read_text(encoding="utf-8"))
    assert flow[True]["schedule"] == [{"cron": "0 11 * * *"}]
    fake = tmp_path / "date"
    fake.write_text(f"#!/bin/sh\necho {day}\n")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(tmp_path / "out"), "CRON": cron}
    subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", flow["jobs"]["turn"]["steps"][0]["run"]], env=env, check=True)
    assert (tmp_path / "out").read_text().strip() == "run=" + expected


def download_job():
    text = (WORKFLOWS / "territorial-download-20261201-18.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["jobs"]["gee"]


@pytest.mark.parametrize("code,result,marked", [(0, 0, False), (75, 0, True), (76, 0, False), (1, 1, False)])
def test_download_step_reports_the_end_of_quota(tmp_path, code, result, marked):
    step = next(s for s in download_job()["steps"] if s.get("id") == "acquire")
    fake = tmp_path / "python"
    fake.write_text(f"#!/bin/sh\necho \"$@\" > arguments\necho working\nexit {code}\n")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(tmp_path / "out"),
           "JOB_STARTED": "100", "MAX_SECONDS": "10", "MIN_FREE_GB": "1", "START": "2026-12-01", "LAST": "", "COUNTRY": "PA", "SOURCE": SOURCE}
    done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert done.returncode == result, done.stderr
    assert "--until 110 " in (tmp_path / "arguments").read_text()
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
