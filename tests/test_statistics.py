import unittest
from unittest.mock import MagicMock
from engine.statistics import summarize
D="COPERNICUS/S2_SR_HARMONIZED"
B=(-89.21,13.69,-89.19,13.71)
class StatisticsTest(unittest.TestCase):
    def setUp(self):
        self.ee=MagicMock()
        self.image=self.ee.Image.return_value
        self.image.bandNames.return_value.getInfo.return_value=["B4","B8"]
        selected=self.image.select.return_value
        selected.projection.return_value.atScale.return_value.getInfo.return_value={"transform":[10,0,0,0,-10,0]}
        self.ee.Geometry.Rectangle.return_value.transform.return_value.bounds.return_value.coordinates.return_value.getInfo.return_value=[[(0,0),(20,0),(20,-20),(0,-20),(0,0)]]
        selected.updateMask.return_value=selected
    def test_statistics(self):
        selected=self.image.select.return_value
        selected.reduceRegion.return_value.getInfo.return_value={"B4_min":1,"B4_max":3,"B4_mean":2,"B4_count":4}
        result=summarize(self.ee,D,D+"/fixture",B,["B4"],10)
        self.assertEqual(result["statistics"][0]["mean"],2)
        self.assertFalse(selected.reduceRegion.call_args.kwargs["bestEffort"])
        self.assertEqual(selected.reduceRegion.call_args.kwargs["maxPixels"],2000000)
    def test_missing(self):
        self.image.select.return_value.reduceRegion.return_value.getInfo.return_value={}
        r=summarize(self.ee,D,D+"/fixture",B,["B4"],10)
        self.assertIsNone(r["statistics"][0]["mean"])
    def test_invalid(self):
        for bands,scale in [([],10),(["B4","B4"],10),(["B4"],0),(["unknown"],10)]:
            with self.assertRaises(ValueError):
                summarize(self.ee,D,D+"/fixture",B,bands,scale)
    def test_foreign_image(self):
        with self.assertRaises(ValueError):
            summarize(self.ee,D,"other/image",B,["B4"],10)
    def test_multiple_tiles_weighted(self):
        selected=self.image.select.return_value
        self.ee.Geometry.Rectangle.return_value.transform.return_value.bounds.return_value.coordinates.return_value.getInfo.return_value=[[(0,0),(15000,0),(15000,-20),(0,-20),(0,0)]]
        selected.reduceRegion.return_value.getInfo.side_effect=[
            {"B4_min":1,"B4_max":3,"B4_mean":2,"B4_count":4},
            {"B4_min":8,"B4_max":8,"B4_mean":8,"B4_count":2}]
        result=summarize(self.ee,D,D+"/fixture",B,["B4"],10)["statistics"][0]
        self.assertEqual(result,{"band":"B4","min":1,"max":8,"mean":4,"count":6})
        self.assertEqual(selected.reduceRegion.call_count,2)
