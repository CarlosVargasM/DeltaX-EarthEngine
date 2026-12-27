"""The wind-only view keeps the 5 % criterion and never carries rain or water."""
import copy
import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("panama_wind_viewer", Path(__file__).resolve().parents[1] / "pilots/panama_wind_viewer.py")
viewer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(viewer)
SITE = "PA-BIOMUSEO-01"


class Gate(unittest.TestCase):
    def setUp(self):
        # Differences read in run 52112381736.
        fields = {"wind_10m": .034, "wind_30m": .006, "wind_60m": .002, "water_depth": .012, "water_velocity": .326, "precipitation": .086, "rain_column": .265}
        accepted = {"numerical_acceptance": True}
        self.meta = {"territory": SITE, "dz_m": .9375}
        self.report = {"relative_rms_threshold": .05, "status": "not_converged", "trials": [
            {"dz_m": 3.75, "numerical": accepted}, {"dz_m": 1.875, "numerical": accepted},
            {"dz_m": .9375, "numerical": accepted, "comparison_with_previous": {k: {"relative": v} for k, v in fields.items()}}]}

    def rejected(self, change):
        report, meta = copy.deepcopy(self.report), dict(self.meta)
        change(report, meta)
        with self.assertRaises(ValueError):
            viewer.gate(report, meta, SITE)

    def test_wind_is_accepted_without_rain_and_water(self):
        previous, last = viewer.gate(self.report, self.meta, SITE)
        self.assertEqual((previous["dz_m"], last["dz_m"]), (1.875, .9375))

    def test_every_height_decides(self):
        for name in ("wind_10m", "wind_30m", "wind_60m"):
            self.rejected(lambda r, m: r["trials"][-1]["comparison_with_previous"][name].update(relative=.0501))

    def test_the_criterion_is_not_relaxed(self):
        self.rejected(lambda r, m: r.update(relative_rms_threshold=.1))

    def test_another_territory_mesh_or_numerical_rejection(self):
        self.rejected(lambda r, m: m.update(territory="PA-ANCON-01"))
        self.rejected(lambda r, m: m.update(dz_m=1.875))
        self.rejected(lambda r, m: r["trials"][1].update(numerical={"numerical_acceptance": False}))


if __name__ == "__main__":
    unittest.main()
