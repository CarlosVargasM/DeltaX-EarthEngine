"""Offline fixtures only; no NASA or GEE requests."""
import json,sqlite3,tempfile,unittest
from pathlib import Path
import h5py,numpy as np
from shapely.geometry import box
from pilots.panama_lidar_native import open_db,extract,IDS,native
class NativeTest(unittest.TestCase):
    def test_gedi_original_and_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/"fixture.h5";geoms={k:box(0,0,1,1) for k in IDS}
            with h5py.File(path,"w") as h:
                b=h.create_group("BEAM0000")
                b["lat_lowestmode"]=[.5,2.0];b["lon_lowestmode"]=[.5,2.0]
                b["shot_number"]=np.array([123456789012345678,1],dtype=np.uint64)
                b["delta_time"]=[100.0,200.0];b["agbd"]=[-9999.,10.]
                b["agbd"].attrs["_FillValue"]=-9999.
                b["l4_quality_flag"]=[0,1]
            db=open_db(root/"native.sqlite",geoms,"fixture")
            g={"id":"fixture"};extract(db,path,"GEDI_L4A_V3",g,geoms);db.commit()
            self.assertEqual(db.execute("select count(*) from sample").fetchone()[0],3)
            row=json.loads(db.execute("select payload from sample limit 1").fetchone()[0])
            self.assertEqual(row["shot_number"],"123456789012345678")
            self.assertEqual(row["agbd"],-9999)
            self.assertEqual(row["l4_quality_flag"],0)
            self.assertEqual(db.execute("select delta_time from sample limit 1").fetchone()[0],100)
            extract(db,path,"GEDI_L4A_V3",g,geoms);db.commit()
            self.assertEqual(db.execute("select count(*) from sample").fetchone()[0],3)
            self.assertEqual(db.execute("pragma integrity_check").fetchone(),("ok",))
            db.close()
    def test_nonfinite(self):
        self.assertIsNone(native(np.float64(float("nan"))))
if __name__=="__main__":unittest.main()
