"""Offline tests only: no NASA or GEE requests."""
import tempfile,unittest
from pathlib import Path
import numpy as np
from shapely.geometry import box
from pilots.panama_lidar_native import open_db,extract,IDS,native,PRODUCTS
class NativeTest(unittest.TestCase):
    def test_active_products(self):
        self.assertEqual(set(PRODUCTS),{"ATL08_V7"})
    def test_disabled_product_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);geoms={k:box(0,0,1,1) for k in IDS}
            db=open_db(root/"native.sqlite",geoms,"fixture")
            try:
                with self.assertRaises(ValueError):
                    extract(db,root/"absent.h5","GEDI_L4A_V3",{"id":"fixture"},geoms)
                self.assertEqual(db.execute("select count(*) from sample").fetchone()[0],0)
                self.assertEqual(db.execute("pragma integrity_check").fetchone(),("ok",))
            finally:db.close()
    def test_nonfinite(self):
        self.assertIsNone(native(np.float64(float("nan"))))
if __name__=="__main__":unittest.main()
