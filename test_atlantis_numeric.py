import copy
import json
import unittest
from pathlib import Path
from engine.atlantis_numeric import aggregate


class AtlantisNumeric(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path("tests/fixtures/atlantis-numeric.json").read_text())

    def test_original_frequency(self):
        r = aggregate(self.data)
        self.assertEqual(r["fraction_basis"], "observation_frequency")
        self.assertEqual([c["flood_fraction"] for c in r["cells"]], [0.5, None, 1.0])
        self.assertEqual([c["valid_observations"] for c in r["cells"]], [2, 0, 3])
        self.assertEqual(r["aggregation"]["version"], "0.1.0rc2")

    def test_spatial_single_day(self):
        self.data.update(fraction_basis="spatial_area_fraction", dates=["2026-12-19"])
        self.data["cells"] = [{"id": "a", "area_ha": 4, "values": [0.5]}]
        self.assertEqual(aggregate(self.data)["fraction_basis"], "spatial_area_fraction")

    def test_spatial_over_time_is_not_area(self):
        self.data["fraction_basis"] = "spatial_area_fraction"
        self.assertEqual(aggregate(self.data)["fraction_basis"], "temporal_mean_spatial_fraction")

    def test_rejections(self):
        for key, invalid in [("country", "CL"), ("fraction_basis", None), ("source", "invalid"), ("dates", ["2026-01-01", "2026-12-18", "2026-12-19"])]:
            with self.subTest(key=key):
                p = copy.deepcopy(self.data)
                p[key] = invalid
                with self.assertRaises(ValueError):
                    aggregate(p)
        for invalid in [0.5, -1, True, 1.1]:
            with self.subTest(invalid=invalid):
                p = copy.deepcopy(self.data)
                p["cells"][0]["values"][0] = invalid
                with self.assertRaises(ValueError):
                    aggregate(p)
        self.data["cells"].append(self.data["cells"][0])
        with self.assertRaises(ValueError):
            aggregate(self.data)


if __name__ == "__main__":
    unittest.main()
