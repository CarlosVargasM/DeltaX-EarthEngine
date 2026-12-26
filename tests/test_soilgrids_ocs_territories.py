import unittest
import sys
from pathlib import Path
import numpy as np
from rasterio.transform import from_origin
from shapely.geometry import box
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from soilgrids_ocs_territories import summarize, hectares

class PolygonOCSTest(unittest.TestCase):
    def setUp(self):
        self.a=from_origin(0,1,.01,.01)
        self.g=box(.005,.985,.015,.995)
        self.ocs=np.array([[100.,200.],[300.,400.]])
        self.ph=np.full((2,2),50.)
    def test_fractional_pixels(self):
        r=summarize(self.g,self.ocs,self.ph,self.a)
        self.assertEqual(r["valid_cells"],4)
        self.assertEqual(r["status"],"complete_modelled")
        self.assertAlmostEqual(r["covered_mean_tC_ha"],250,delta=.1)
        self.assertAlmostEqual(r["territorial_soil_tC"],r["covered_mean_tC_ha"]*hectares(self.g),places=5)
    def test_mask_partial(self):
        self.ph[0,0]=0
        r=summarize(self.g,self.ocs,self.ph,self.a)
        self.assertEqual(r["status"],"partial_modelled")
        self.assertIsNone(r["territorial_soil_tC"])
        self.assertAlmostEqual(r["coverage_pct"],75,delta=.1)
    def test_valid_zero(self):
        self.ocs[:]=0
        r=summarize(self.g,self.ocs,self.ph,self.a)
        self.assertEqual(r["status"],"complete_modelled")
        self.assertEqual(r["territorial_soil_tC"],0)
    def test_missing(self):
        self.ph[:]=0
        r=summarize(self.g,self.ocs,self.ph,self.a)
        self.assertEqual(r["status"],"unavailable")
        self.assertIsNone(r["covered_soil_tC"])
    def test_extent_partial(self):
        r=summarize(box(-.005,.985,.015,.995),self.ocs,self.ph,self.a)
        self.assertEqual(r["status"],"partial_modelled")
if __name__=="__main__":
    unittest.main()
