import unittest
from unittest.mock import MagicMock
from engine.monthly import windows,counts
class MonthlyTest(unittest.TestCase):
    def test_thirteen_months(self):
        w=list(windows("2025-12-01","2026-12-04"))
        self.assertEqual(len(w),13)
        self.assertEqual(w[-1],("2026-12","2026-12-01","2026-12-05"))
    def test_counts(self):
        ee=MagicMock()
        ee.Dictionary.return_value.getInfo.return_value={"2026-01":3,"2026-02":0}
        r=counts(ee,"COPERNICUS/S2_SR_HARMONIZED",[-89,13,-88,14],"2026-01-01","2026-02-01")
        self.assertEqual([x["scenes"] for x in r],[3,0])
    def test_invalid(self):
        with self.assertRaises(ValueError):list(windows("2026-03-01","2026-02-01"))
