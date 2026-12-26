import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from forest_reference_territories import summarize
from shapely.geometry import box
class TestReferences(unittest.TestCase):
    def test_partition(self):
        g=box(0,0,2,1);r=summarize(g,[("A",box(0,0,1,1)),("B",box(1,0,2,1))])
        self.assertAlmostEqual(r["coverage_pct"],100);self.assertAlmostEqual(r["ambiguous_ha"],0)
    def test_overlap(self):
        g=box(0,0,2,1);r=summarize(g,[("A",g),("B",box(0,0,1,1))])
        self.assertAlmostEqual(r["coverage_pct"],50);self.assertAlmostEqual(r["ambiguous_ha"],r["area_ha"]/2)
    def test_same_class_dissolve(self):
        g=box(0,0,2,1);r=summarize(g,[("A",g),("A",g)])
        self.assertAlmostEqual(r["coverage_pct"],100)
    def test_unknown(self):
        g=box(0,0,2,1);r=summarize(g,[(None,box(0,0,1,1))])
        self.assertEqual(r["status"],"unavailable");self.assertAlmostEqual(r["unlabelled_ha"],r["area_ha"]/2)
    def test_outside(self):
        g=box(0,0,2,1);r=summarize(g,[("A",box(3,0,4,1))]);self.assertEqual(r["coverage_pct"],0)
if __name__=="__main__":unittest.main()
