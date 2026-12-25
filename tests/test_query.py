import unittest
from unittest.mock import MagicMock
from engine.query import validate, search

B=(-89.21,13.69,-89.19,13.71)
D="COPERNICUS/S2_SR_HARMONIZED"
class QueryTest(unittest.TestCase):
    def test_inclusive_date(self):
        self.assertEqual(validate(D,B,"2026-11-01","2026-11-30"),("2026-11-01","2026-12-01"))
    def test_invalid_bounds(self):
        with self.assertRaises(ValueError):
            validate(D,(0,1,-1,2),"2026-11-01","2026-11-30")
    def test_private_id(self):
        with self.assertRaises(ValueError):
            validate("users/x/private",B,"2026-11-01","2026-11-30")
    def test_empty(self):
        ee=MagicMock()
        c=ee.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value
        c.size.return_value.getInfo.return_value=0
        r=search(ee,D,B,"2026-11-01","2026-11-30")
        self.assertEqual(r["observations"],[])
        c.sort.assert_not_called()
    def test_metadata(self):
        ee=MagicMock()
        c=ee.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value
        c.size.return_value.getInfo.return_value=2
        c.sort.return_value.limit.return_value.getInfo.return_value={"features":[{"id":"synthetic","properties":{"system:time_start":0},"bands":[{"id":"B4"}]}]}
        r=search(ee,D,B,"2026-11-01","2026-11-30",1)
        self.assertTrue(r["truncated"])
        self.assertEqual(r["observations"][0]["bands"],["B4"])
        self.assertIsNone(r["observations"][0]["cloud_scene_pct"])
        c.filterDate.assert_not_called()
        ee.ImageCollection.return_value.filterBounds.return_value.filterDate.assert_called_once_with("2026-11-01","2026-12-01")
    def test_historical_and_unbounded_pages(self):
        self.assertEqual(validate(D,B,"2020-01-01","2026-12-23"),("2020-01-01","2026-12-24"))
        ee=MagicMock()
        col=ee.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value
        col.size.return_value.getInfo.return_value=205
        ordered=col.sort.return_value
        ordered.toList.side_effect=lambda n,offset: MagicMock(**{"getInfo.return_value":[{"id":str(i)} for i in range(offset,offset+n)]})
        report=search(ee,D,B,"2020-01-01","2026-12-23")
        self.assertEqual(report["returned"],205)
        self.assertFalse(report["truncated"])
        self.assertEqual(len({r["id"] for r in report["observations"]}),205)
        self.assertEqual(ordered.toList.call_count,3)
