"""Preserved numerical archives: exact restoration and reading. No provider access."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import archive_api as api
from fastapi import HTTPException
from restore_numeric_archives import restore

ARCHIVES = ROOT / "data" / "native-archives"
WORLD = [-180, -89, 180, 89]


def manifests():
    """Stored observations of every archive, by SHA-256."""
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in ARCHIVES.rglob("manifest*.json")]
    return {r.get("sha256") or r["sqlite_sha256"]: r["observations"] for r in rows}


class NativeArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        restore(ARCHIVES, cls.folder)
        env = mock.patch.dict(os.environ, {"DELTAX_EE_SQL_DIR": folder.name})
        env.start()
        cls.addClassCleanup(env.stop)
        for key in ("DELTAX_EE_S2_SQL", "DELTAX_EE_DEM_SQL"):
            os.environ.pop(key, None)

    def search(self, start, collections):
        found = api.scene_search(api.SceneSearch(collections=list(collections), bbox=WORLD,
                                                 datetime=start + "T00:00:00Z/2026-12-31T23:59:59Z"))
        return found["features"]

    def test_every_archive_is_restored_with_its_observations(self):
        stored = {}
        for path in self.folder.glob("*.sqlite"):
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                stored[path.name[:64]] = db.execute("SELECT count(*) FROM observation").fetchone()[0]
        self.assertEqual(stored, manifests())

    def test_a_period_that_starts_before_2001_keeps_the_later_scenes(self):
        recent = [f["id"] for f in self.search("2020-01-01", ["landsat9"])]
        self.assertTrue(recent)
        self.assertEqual(recent, [f["id"] for f in self.search("1999-01-01", ["landsat9"])])

    def test_scenes_keep_platform_and_cloud_cover(self):
        scenes = self.search("2026-11-01", ["sentinel-2-l2a"])
        self.assertTrue(scenes)
        for scene in scenes:
            self.assertEqual(scene["properties"]["native_source"], "s2_l2")
            self.assertIsNotNone(scene["properties"]["platform"])
            self.assertIsNotNone(scene["properties"]["eo:cloud_cover"])

    def test_an_archive_without_observations_is_not_an_empty_success(self):
        for source in ("s2_l2", "landsat8"):
            with self.assertRaises(HTTPException) as raised:
                api.observations("SV-05", source)
            self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(api.observations("PA-PNM-01", "s2_l2").status_code, 200)


if __name__ == "__main__":
    unittest.main()
