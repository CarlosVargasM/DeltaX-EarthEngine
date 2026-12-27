import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from geospatial_source_bridge import load_shared, main


class TestBridge(unittest.TestCase):
    def setUp(self):
        self.mrv = Path(os.environ["DELTAX_MRV_REVIEWED_CHECKOUT"])
        self.shared = load_shared(self.mrv)

    def test_uses_master_from_mrv(self):
        d = self.shared["geospatial_adapters"].master_inventory(self.mrv)
        expected=hashlib.sha256((self.mrv/"engine/DeltaX-Master-Geometries.json").read_bytes()).hexdigest()
        self.assertEqual(d["master_sha256"], expected)
        self.assertTrue(d["territories"])

    def test_uses_same_numerical_functions(self):
        adapters=self.shared["geospatial_adapters"]
        self.assertIs(load_shared(self.mrv)["geospatial_adapters"].native_pixels,adapters.native_pixels)
        self.assertEqual(adapters.REGISTRY["gedi_l2a_v3"]["version"],"003")
        self.assertEqual(adapters.REGISTRY["gedi_l2a_v2"]["version"],"002")

    def test_forward_catalog_only_and_dynamic_master(self):
        args=["--master-root",str(self.mrv),"--territory","all","--source","s2_earthsearch","--catalog-only"]
        with patch.object(self.shared["geospatial_adapters"],"main") as call:
            main(["--mrv-root",str(self.mrv),*args])
            call.assert_called_once_with(args)

    def test_missing_checkout_fails(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(RuntimeError,"not the reviewed revision"):
                load_shared(d)

if __name__ == "__main__":
    unittest.main()
