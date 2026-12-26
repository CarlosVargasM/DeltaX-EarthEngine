import copy
import unittest

from pilots.coffee_probability import SCOPE, YEARS, records

GEOMETRY = {"sha256": "a" * 64, "parcel_count": 645}
STATS = {str(y): {"total_m2": 4_900_000.0, "observed_m2": 4_800_000.0, "weighted_m2": 1_200_000.0} for y in YEARS}


class CoffeeProbabilityTest(unittest.TestCase):
    def changed(self, **values):
        s = copy.deepcopy(STATS)
        s["2020"].update(values)
        return s

    def test_area_weighted_mean_per_year(self):
        out = records("SV-05", STATS, GEOMETRY)
        self.assertEqual([r["year"] for r in out], [2018, 2020, 2022, 2024])
        self.assertEqual(out[0]["probability_mean"], 0.25)
        self.assertEqual(out[0]["observed_ha"], 480)
        self.assertEqual(out[0]["coverage_pct"], 97.959)

    def test_never_classifies_coffee_and_declares_scope(self):
        for r in records("SV-05", STATS, GEOMETRY):
            self.assertIsNone(r["classified_ha"])
            self.assertIsNone(r["threshold"])
            self.assertEqual(r["geometry_scope"], SCOPE)
            self.assertEqual(r["geometry_sha256"], "a" * 64)

    def test_zero_probability_is_a_real_value(self):
        self.assertEqual(records("SV-05", self.changed(weighted_m2=0.0), GEOMETRY)[1]["probability_mean"], 0)

    def test_missing_or_inconsistent_results_stop(self):
        for bad in ({"weighted_m2": None}, {"observed_m2": 0.0}, {"observed_m2": 5_900_000.0},
                    {"weighted_m2": 4_900_000.0}, {"weighted_m2": float("nan")}):
            with self.subTest(bad), self.assertRaises(RuntimeError):
                records("SV-05", self.changed(**bad), GEOMETRY)


if __name__ == "__main__":
    unittest.main()
