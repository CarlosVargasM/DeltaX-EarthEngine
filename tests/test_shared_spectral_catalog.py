"""No network calls: shared MRV formulas run on physical aligned reflectances."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pilots"))
import spectral_catalog as cat
class SharedCatalogTests(unittest.TestCase):
    def test_scalar_formulas_and_masks(self):
        x={"B08":.6,"B04":.2,"B03":.3,"B02":.1,"B05":.4,"B06":.5,"B11":.25,"B12":.2}
        self.assertEqual(len(cat.INDICES),34)
        self.assertEqual(len(cat.CORE),6)
        for k in cat.INDICES:
            self.assertIsNotNone(cat.evaluate(k,x,4),k)
        self.assertAlmostEqual(cat.evaluate("NDVI",x,4),.5)
        self.assertIsNone(cat.evaluate("NDVI",x,6))
        self.assertIsNotNone(cat.evaluate("NDWI",x,6))
        self.assertIsNotNone(cat.evaluate("NDSI_SNOW",x,11))
        self.assertEqual(cat.resolve("NDII"),"NDMI")
        self.assertAlmostEqual(cat.evaluate("NDMI",x,4),-cat.evaluate("NDBI",x,4))
if __name__=="__main__":unittest.main()
