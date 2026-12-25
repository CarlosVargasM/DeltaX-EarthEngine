"""Offline checks of the shared SoilGrids archive and its decoding."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import soilgrids_archive as archive


def raw_values(ident, **override):
    base = {"phh2o": 61, "soc": 200, "bdod": 125, "sand": 300, "silt": 300, "clay": 400, "cec": 250}
    base.update(override)
    return {(p, d, s): {ident: base[p]} for p in archive.PROPERTIES for d in archive.DEPTHS for s in archive.STATISTICS}


class SoilGridsArchiveTest(unittest.TestCase):
    row = {"id": "X", "name": "X", "country": "SV", "longitude": -88.0, "latitude": 13.0, "coordinate_status": "master_reference"}

    def test_units(self):
        record = archive.assemble([self.row], raw_values("X"))[0]
        self.assertEqual(record["status"], "available")
        self.assertEqual({p: record["values"][p][0][0] for p in archive.PROPERTIES},
                         {"phh2o": 6.1, "soc": 20.0, "bdod": 1.25, "sand": 30.0, "silt": 30.0, "clay": 40.0, "cec": 25.0})

    def test_masked_cell_is_missing_not_zero(self):
        record = archive.assemble([self.row], raw_values("X", phh2o=0, sand=0))[0]
        self.assertEqual(record["status"], "no_soilgrids_value_at_point")
        self.assertTrue(all(v is None for rows in record["values"].values() for cell in rows for v in cell))

    def test_real_zero_and_saturated_values(self):
        record = archive.assemble([self.row], raw_values("X", sand=0, clay=32767))[0]
        self.assertEqual(record["values"]["sand"][0][0], 0)
        self.assertIsNone(record["values"]["clay"][0][0])

    def test_territory_without_point_is_kept(self):
        rows = archive.territories([{"id": "N", "name": "N", "country": "PE"}], {"cooperatives": {}}, [])
        self.assertIsNone(rows[0]["longitude"])
        self.assertEqual(archive.assemble(rows, raw_values("X"))[0]["status"], "no_soilgrids_value_at_point")

    def test_published_archive(self):
        report = json.loads((ROOT / "data" / "soilgrids" / "territories.json").read_text(encoding="utf-8"))
        self.assertEqual(report["license"], "CC BY 4.0")
        self.assertEqual(len({t["id"] for t in report["territories"]}), len(report["territories"]))
        self.assertTrue(any(t["status"] == "available" for t in report["territories"]))
        for territory in (t for t in report["territories"] if t["status"] == "available"):
            for prop, layers in territory["values"].items():
                self.assertEqual(len(layers), len(report["depths_cm"]))
                for mean, low, high in layers:
                    self.assertLessEqual(low, high, (territory["id"], prop))
            for i in range(len(report["depths_cm"])):
                texture = sum(territory["values"][p][i][0] for p in ("sand", "silt", "clay"))
                self.assertAlmostEqual(texture, 100, delta=2, msg=territory["id"])


if __name__ == "__main__":
    unittest.main()
