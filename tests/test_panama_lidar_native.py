"""Offline tests only: no NASA or GEE requests."""
import tempfile,unittest
from contextlib import closing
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
    def test_master_change_only_discards_the_changed_territory(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"native.sqlite"
            with closing(open_db(path,{"a":box(0,0,1,1),"b":box(1,1,2,2)},"one")) as db, db:
                db.execute("insert into granule values('P','g',null,null,'processed',null)")
                db.executemany("insert into sample values('P','g','f','b',?,-1,?,0,0,0,'{}')",[(1,"a"),(2,"b")])
            with closing(open_db(path,{"a":box(0,0,1,1),"b":box(1,1,3,3),"c":box(4,4,5,5)},"two")) as db:
                self.assertEqual(db.execute("select territory from sample").fetchall(),[("a",)])
                self.assertEqual(db.execute("select status from granule").fetchone(),("pending",))
                self.assertEqual(db.execute("select id,snapshot_sha256 from scope order by id").fetchall(),[(k,"two") for k in "abc"])
    def test_nonfinite(self):
        self.assertIsNone(native(np.float64(float("nan"))))
if __name__=="__main__":unittest.main()
