"""The vertical refinement stops only when the final fields agree; the 15 s fields never decide it."""
import contextlib
import importlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pyproj  # noqa: F401  Loaded here because the stubs below are removed together with what is first imported with them.
import scipy.interpolate  # noqa: F401
import shapely.ops  # noqa: F401

FIELDS = ("wind_10m", "wind_30m", "wind_60m", "water_depth", "water_velocity", "precipitation", "rain_column")


def load():
    stubs = {name: types.ModuleType(name) for name in ("runtime", "panama_cfd_view", "panama_native_view", "plotly", "plotly.graph_objects")}
    stubs["runtime"].execute = None
    stubs["panama_native_view"].build_view = lambda run, root, out: Path(out).write_text("viewer")
    stubs["plotly"].graph_objects = stubs["plotly.graph_objects"]
    folder = str(Path(__file__).resolve().parents[1] / "pilots")
    with mock.patch.dict(sys.modules, stubs), mock.patch.object(sys, "path", [folder, *sys.path]):
        sys.modules.pop("panama_cfd_integrated", None)
        return importlib.import_module("panama_cfd_integrated"), stubs


class RefinementTest(unittest.TestCase):
    def refine(self, final, half, levels):
        """final and half give the value of every field for one spacing."""
        module, stubs = load()

        def prepare(root, tid, dz):
            return {"dx": 10.0, "dz": dz}, {"grid_shape": [1, 1, 1]}, None, np.ones((1, 1), bool), {}

        def execute(cfg, seconds, runs, registry, frames=None):
            folder = runs / "run"
            folder.mkdir(parents=True)
            for n, t in enumerate((0.0, 15.0, 30.0)):
                np.savez(folder / f"frame_{n:03d}.npz", time_s=t, value=(half if t == 15 else final)(cfg["dz"]))
            registry.write_text("")
            return {"run_id": "run", "diagnostics": {"steps": 2, "numerical_acceptance": True}}

        def metrics(frame, inside):
            with np.load(frame) as f:
                return {k: np.full(3, float(f["value"])) for k in FIELDS}

        module.prepare, module.execute, module.final_metrics = prepare, execute, metrics
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(sys.modules, stubs), contextlib.redirect_stdout(io.StringIO()):
            out, error = Path(folder) / "out", None
            try:
                module.run_refinement(Path(folder), "PA-BIOMUSEO-01", out, levels)
            except RuntimeError as e:
                error = str(e)
            return json.loads((out / "vertical_convergence.json").read_text()), error, (out / "PA-BIOMUSEO-01-CFD.html").exists()

    def test_it_stops_at_the_first_mesh_that_agrees(self):
        report, error, viewer = self.refine(lambda dz: 1 + dz / 50, lambda dz: 1, (15.0, 7.5, 3.75, 1.875, 0.9375))
        self.assertEqual((report["status"], report["selected_dz_m"], error, viewer), ("converged_screening", 1.875, None, True))  # 7.0 % at 3.75 m, 3.6 % at 1.875 m

    def test_the_information_at_15_s_never_accepts_a_mesh(self):
        report, error, viewer = self.refine(lambda dz: 1 + dz, lambda dz: 1, (15.0, 7.5, 3.75))
        self.assertEqual((report["status"], report["selected_dz_m"], viewer), ("not_converged", None, False))
        self.assertIn("not demonstrated", error)
        self.assertEqual(report["trials"][-1]["information_at_15_s"]["wind_10m"]["relative"], 0)

    def test_only_the_compared_frames_of_an_earlier_mesh_are_kept(self):
        module, _ = load()
        with tempfile.TemporaryDirectory() as folder:
            for i in range(31):
                np.savez(Path(folder) / f"frame_{i:09d}.npz", time_s=float(i))
            module.keep_compared(Path(folder))
            self.assertEqual([f.name for f in sorted(Path(folder).glob("*.npz"))], [f"frame_{i:09d}.npz" for i in (0, 15, 30)])


if __name__ == "__main__":
    unittest.main()
