"""Territorial stock: masters, model, support and changes. No network."""
import base64
import gzip
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
import territorial_stock as ts


def masters(folder, parcels, area=10, country="SV", sites=()):
    raw = json.dumps({"features": [{"id": str(n), "geometry": mapping(p)} for n, p in enumerate(parcels)]}).encode()
    record = {"geometry_gzip": base64.b64encode(gzip.compress(raw)).decode(), "sha256": hashlib.sha256(raw).hexdigest(),
              "target_ha": 10, "union_area_ha": 9.9}
    rows = [{"id": "T-1", "name": "Uno", "country": country, "reported_area_ha": area}]
    rows += [{"id": s, "name": s, "country": "PA", "reported_area_ha": None} for s in sites]
    geometry = {"cooperatives": {"T-1": record},
                "additional_sites": {s: {"geometry": mapping(box(-79.5, 8.9, -79.49, 8.91)), "area_ha": 1} for s in sites}}
    Path(folder, ts.COOPERATIVES).write_text(json.dumps(rows), encoding="utf-8")
    Path(folder, ts.GEOMETRIES).write_text(json.dumps(geometry), encoding="utf-8")


class Masters(unittest.TestCase):
    def test_any_territory_comes_from_the_master(self):
        with tempfile.TemporaryDirectory() as folder:
            masters(folder, [box(-88, 13, -87.999, 13.001)], sites=("PA-9",))
            found, source = ts.load_territories(folder)
        self.assertEqual(list(found), ["T-1", "PA-9"])
        self.assertEqual((found["T-1"]["parcel_count"], found["T-1"]["master_area_ha"]), (1, 9.9))
        self.assertEqual(len(source["geometries_sha256"]), 64)

    def test_changed_area_or_geometry_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            masters(folder, [box(-88, 13, -87.999, 13.001)], area=11)
            with self.assertRaisesRegex(ValueError, "Area changed"):
                ts.load_territories(folder)
            masters(folder, [box(-88, 13, -87.999, 13.001)])
            path = Path(folder, ts.GEOMETRIES)
            path.write_text(path.read_text().replace('"sha256": "', '"sha256": "0'))
            with self.assertRaisesRegex(ValueError, "digest"):
                ts.load_territories(folder)


class Model(unittest.TestCase):
    def test_support_measures_the_exact_area_once(self):
        a, b = box(-88.0004, 13, -87.9996, 13.0008), box(-88, 13, -87.9992, 13.0008)
        parts = ts.clusters([a, b])
        total = sum(ts.support(g, 32616)["hectares"].sum() for _, g in parts)
        self.assertAlmostEqual(total, ts.support(a.union(b), 32616)["hectares"].sum(), places=6)

    def test_approved_formula_and_exclusions(self):
        red, nir = np.array([[.1, .1, .1, .3, np.nan]]), np.array([[.3, .3, .11, .1, .3]])
        r = ts.estimate(red, nir, np.array([[4, 9, 5, 4, 4]]), np.full((1, 5), .01))
        self.assertAlmostEqual(r["biomass_t"][0, 0], (.5 - .2) * 80 * .01)
        # Cloud, density below zero, negative NDVI and missing pixels have no value.
        self.assertTrue(np.isnan(r["biomass_t"][0, 1:]).all())
        self.assertAlmostEqual(r["coverage"], .4)

    def test_change_uses_only_the_common_support(self):
        def entry(values):
            values = np.array([values], float)
            return {"status": "calculated", "biomass_t": values, "ndvi": np.where(np.isfinite(values), .5, np.nan),
                    "hectares": np.full((1, 3), .01), "epsg": 1, "scene": "s", "datetime": "2026-01-01"}
        months = [{"month": "2026-01", "partial": False, "groups": {"k": entry([1, 2, np.nan])}},
                  {"month": "2026-02", "partial": False, "groups": {"k": entry([3, np.nan, 9])}},
                  {"month": "2026-03", "partial": False, "groups": {"k": {"status": "no_data", "errors": []}}},
                  {"month": "2026-04", "partial": True, "groups": {"k": {"status": "processing_error", "errors": ["x"]}}}]
        territory = {k: None for k in ("id", "name", "country", "scope", "parcel_count", "geometry_sha256", "master_area_ha", "reported_area_ha")}
        rows = ts.summarize(territory, ["k"], {"k": .03}, months)["months"]
        self.assertEqual((rows[1]["delta_biomass_t"], rows[1]["area_common_ha"]), (2, .01))
        self.assertEqual([r["status"] for r in rows], ["calculated", "calculated", "no_data", "processing_error"])
        self.assertIsNone(rows[2]["biomass_t"])
        self.assertAlmostEqual(rows[0]["co2_t"], 3 * .47 * 44 / 12, places=3)

    def test_partition_keeps_every_covered_cluster_once(self):
        def item(name, west):
            return {"id": name, "properties": {"proj:epsg": 32616}, "assets": {"red": {"proj:shape": [100, 100], "proj:transform": [10, 0, west, 0, -10, 1000]}}}
        groups = {str(n): {"windows": {32616: {"bounds": (x, 0, x + 20, 20)}}} for n, x in enumerate([0, 500, 900, 1500, 5000])}
        units = ts.partition(groups, [item("a", 0), item("b", 800), item("a2", 0)])
        self.assertEqual(sorted(k for g, _ in units for k in g), ["0", "1", "2", "3"])
        scenes = {k: sorted(i["id"] for i in s) for g, s in units for k in g}
        self.assertEqual((scenes["0"], scenes["2"], scenes["3"]), (["a", "a2"], ["a", "a2", "b"], ["b"]))

    def test_months_and_partial_month(self):
        self.assertEqual(list(ts.months_between("2025-11", "2026-02")), ["2025-11", "2025-12", "2026-01", "2026-02"])
        self.assertEqual(ts.month_window("2026-02", date(2026, 2, 10)), (date(2026, 2, 1), date(2026, 2, 10), True))


class Repository(unittest.TestCase):
    def test_panama_provenance_copy_equals_the_master_scope(self):
        """The archived LiDAR products cite this file; its polygons must stay those of the master."""
        path = Path(__file__).resolve().parents[1] / "pilots/panama_nov2026.geojson"
        self.assertEqual({f["properties"]["territory_id_proposed"] for f in json.loads(path.read_text(encoding="utf-8"))["features"]},
                         {"PA-BIOMUSEO-01", "PA-ANCON-01", "PA-PNM-01"})

    def test_no_operation_uses_the_retired_pilot(self):
        root = Path(__file__).resolve().parents[1]
        for folder in ("pilots", "engine", "site", ".github/workflows", "cfd"):
            for path in (root / folder).rglob("*"):
                if path.suffix in {".py", ".mjs", ".js", ".html", ".yml", ".md", ".json"}:
                    text = path.read_text(encoding="utf-8")
                    for word in ("PILOT-" + "10HA", "026_pilot" + "_scope", "piloto-san" + "-carlos"):
                        self.assertFalse(word in text, f"{path}: {word}")


class ExtendTests(unittest.TestCase):
    @staticmethod
    def series(*months, geometry="a"):
        rows = [{"month": m, "partial": False, "status": "calculated", "area_valid_ha": 1.0, "biomass_t": b, "scenes": [m]} for m, b in months]
        return {"schema": "s", "model": {}, "imagery": {}, "territory": {"geometry_sha256": geometry}, "months": rows}

    def test_history_is_kept_and_new_months_follow(self):
        joined = ts.extend(self.series(("2025-11", 1), ("2025-12", 2), ("2026-01", 3)), self.series(("2025-12", 2), ("2026-01", 4), ("2026-02", 5)))
        self.assertEqual([(m["month"], m["biomass_t"]) for m in joined["months"]], [("2025-11", 1), ("2025-12", 2), ("2026-01", 4), ("2026-02", 5)])
        self.assertEqual(ts.previous_month("2026-01"), "2025-12")

    def test_series_that_cannot_be_joined_are_rejected(self):
        old = self.series(("2025-11", 1), ("2025-12", 2))
        for new in (self.series(("2025-12", 9), ("2026-01", 4)), self.series(("2026-01", 4)),
                    self.series(("2025-11", 1)), self.series(("2025-12", 2), ("2026-01", 4), geometry="b")):
            with self.assertRaises(ValueError):
                ts.extend(old, new)


class AnnualTest(unittest.TestCase):
    @staticmethod
    def month(name, value, **extra):
        return {"month": name, "partial": False, "status": "calculated", "biomass_t_ha": value / 2, "co2_t_ha": value, **extra}

    def test_only_months_calculated_in_both_years_count(self):
        months = [self.month(f"2025-{n:02d}", 10) for n in range(1, 7)] + [self.month("2025-07", 90)]
        months += [self.month(f"2026-{n:02d}", 20) for n in range(1, 7)] + [self.month("2026-08", 99, partial=True)]
        self.assertEqual(ts.annual(months), {"first_month": "2025-07", "last_month": "2026-06", "months": 6,
                                             "biomass_t_ha": 10, "co2_t_ha": 20, "previous_co2_t_ha": 10})
        self.assertIsNone(ts.annual(months[1:]))
        self.assertIsNone(ts.annual([]))

    def test_the_series_folder_holds_only_series(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/gee-territory-check.yml").read_text(encoding="utf-8")
        self.assertNotIn("site/territorial-stock/", workflow)


if __name__ == "__main__":
    unittest.main()


def test_a_momentary_refusal_is_tried_again_and_a_missing_file_is_not(monkeypatch):
    import io
    from urllib.error import HTTPError

    import territorial_stock as module
    calls = []

    def answer(codes):
        calls.clear()

        def urlopen(request, timeout):
            calls.append(1)
            code = codes[len(calls) - 1]
            if code != 200:
                raise HTTPError(request.full_url, code, "refused", {}, None)
            return io.BytesIO(b"master")
        monkeypatch.setattr(module, "urlopen", urlopen)

    answer([503, 503, 200])
    assert module.fetch("https://example.org/a", waits=(0, 0, 0)) == b"master" and len(calls) == 3
    answer([404])
    with pytest.raises(HTTPError):
        module.fetch("https://example.org/a", waits=(0, 0, 0))
    assert len(calls) == 1
    answer([503] * 4)
    with pytest.raises(HTTPError):
        module.fetch("https://example.org/a", waits=(0, 0, 0))
    assert len(calls) == 4
