import unittest
from unittest.mock import MagicMock
from engine.terrain import grid, terrain, lidar
B=(-89.21,13.69,-89.19,13.71)
class TerrainTest(unittest.TestCase):
    def test_grid(self):
        x,y=grid(B,8)
        self.assertEqual(len(x),8)
        self.assertTrue(B[0]<x[0]<x[-1]<B[2])
    def test_large(self):
        # Wide authorized areas are gridded, not rejected; an invalid size still fails.
        x,y=grid((-90,13,-89,14),200)
        self.assertEqual((len(x),len(y)),(200,200))
        with self.assertRaises(ValueError):
            grid((-90,13,-89,14),0)
    def test_missing(self):
        ee=MagicMock()
        ee.Image.return_value.select.return_value.sampleRegions.return_value.getInfo.return_value={"features":[{"properties":{"i":0,"j":1,"elevation":123}}]}
        result=terrain(ee,B,8)
        self.assertEqual(result["z_m"][1][0],123)
        self.assertIsNone(result["z_m"][0][0])
        self.assertEqual(result["valid"],1)
    def test_no_lidar_month(self):
        ee=MagicMock()
        c=ee.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value.sort.return_value
        c.size.return_value.getInfo.return_value=0
        self.assertEqual(lidar(ee,B,"2025-01-01","2025-01-31")["points"],[])
