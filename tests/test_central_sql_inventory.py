"""Offline guards for resuming existing SQL without spending provider quota."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

import pytest
from shapely.geometry import box, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pilots"))
import panama_numeric as engine
import territorial_date_download as adapter
from central_sql_inventory import inventory, ArchiveError

GEOMS = {"PA-test": box(0, 0, 1, 1)}
SOURCE = "s2_l2"


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "PA-s2_l2.sqlite"
    db = engine.db_open(path)
    db.execute("INSERT INTO territory VALUES (?,?)", ("PA-test", json.dumps(mapping(GEOMS["PA-test"]))))
    db.execute("INSERT INTO acquisition VALUES (?,?,?,?,?,?)", (SOURCE, "scene", "1796169600000", "C", "test", "{}"))
    db.execute("INSERT INTO grid VALUES (?,?,?)", ("g", "EPSG:4326", "[1,0,0,0,1,0]"))
    db.execute("INSERT INTO variable VALUES (?,?,?,?,?)", (SOURCE, "scene", "red", "g", "int16"))
    db.executemany("INSERT INTO observation VALUES (?,?,?,?,?,?,?,?,?)", [
        ("PA-test", SOURCE, "scene", "red", "g", 0, 0, 42, 1),
        ("PA-test", SOURCE, "scene", "red", "g", 1, 0, None, 0),
    ])
    db.executemany("INSERT INTO progress VALUES (?,?,?,?,?,?,?,?)", [
        ("PA-test", SOURCE, "scene", "red", "done", 2, 1, None),
        ("PA-test", SOURCE, "scene", "empty", "done", 0, 0, None),
        ("PA-test", SOURCE, "scene", "nir", "error", None, None, "quota"),
    ])
    db.commit()
    db.close()
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mutate(path, sql):
    with sqlite3.connect(path) as db:
        db.execute(sql)


def test_read_only_counts_and_pending_status(archive):
    before = digest(archive)
    result = inventory(archive, SOURCE, GEOMS)
    assert result["acquisitions"] == 1
    assert result["observations"] == 2
    assert result["valid_observations"] == 1
    assert result["completed_bands"] == 2
    assert result["progress"][1]["status"] == "error"
    assert digest(archive) == before


def test_missing_never_created(tmp_path):
    path = tmp_path / "never.sqlite"
    with pytest.raises(ArchiveError, match="unavailable"):
        inventory(path, SOURCE)
    assert not path.exists()


@pytest.mark.parametrize("sql,match", [
    ("DELETE FROM observation WHERE col=1", "Completed band disagrees"),
    ("UPDATE observation SET value=99 WHERE valid=0", "Completed band disagrees"),
    ("DELETE FROM acquisition", "no acquisition"),
    ("DELETE FROM grid", "no native grid"),
    ("UPDATE progress SET source='other'", "different source"),
    ("DROP TABLE progress", "Unexpected native key"),
])
def test_inconsistent_archive_fails_closed(archive, sql, match):
    mutate(archive, sql)
    before = digest(archive)
    with pytest.raises(ArchiveError, match=match):
        inventory(archive, SOURCE, GEOMS)
    assert digest(archive) == before


def test_wrong_geometry_rejected(archive):
    with pytest.raises(ArchiveError, match="differs from master"):
        inventory(archive, SOURCE, {"PA-test": box(1, 1, 2, 2)})


def test_no_provider_contact_for_inventory(archive):
    args = ["tool", "--country", "PA", "--source", SOURCE, "--output", str(archive),
            "--start", "2026-12-01", "--end", "2026-12-02", "--inventory-only"]
    before = digest(archive)
    with patch.object(sys, "argv", args), patch.object(adapter, "territories", return_value=GEOMS), patch.object(engine, "run") as remote:
        adapter.main()
        remote.assert_not_called()
    assert digest(archive) == before


def test_missing_resume_never_contacts_provider(tmp_path):
    path = tmp_path / "never.sqlite"
    args = ["tool", "--country", "PA", "--source", SOURCE, "--output", str(path),
            "--start", "2026-12-01", "--end", "2026-12-02"]
    with patch.object(sys, "argv", args), patch.object(adapter, "territories", return_value=GEOMS), patch.object(engine, "run") as remote:
        with pytest.raises(SystemExit) as exc:
            adapter.main()
        assert exc.value.code == 2
        remote.assert_not_called()
    assert not path.exists()
