import sys,tempfile,unittest
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pilots"))
import h5py
from shapely.geometry import box
from lidar_additional_native import extract,LAYOUTS
from panama_lidar_native import open_db

class NativeTests(unittest.TestCase):
    def test_layouts(self):
        for product,(_,sub,lat,lon) in LAYOUTS.items():
            with self.subTest(product=product),tempfile.TemporaryDirectory() as d:
                p=Path(d)/"native.h5"
                beam="gt1l" if product=="ATL03" else "BEAM0000"
                with h5py.File(p,"w") as h:
                    g=h.create_group(beam+"/"+sub if sub else beam)
                    g.create_dataset(lat,data=[1.,1.,5.,1.])
                    g.create_dataset(lon,data=[1.,1.,5.,1.])
                    g.create_dataset("delta_time",data=[10.,30.,10.,11.])
                    g.create_dataset("value",data=[3.,4.,5.,6.])
                geoms={"a":box(0,0,2,2),"b":box(0,0,1,1)}
                with closing(open_db(Path(d)/"data.sqlite",geoms,"fixture")) as db, db:
                    for _ in range(2):extract(db,p,product,"fixture",geoms,(10,20))
                    self.assertEqual(db.execute("SELECT count(*) FROM sample").fetchone()[0],4)
                    self.assertEqual(db.execute("SELECT DISTINCT native_index FROM sample ORDER BY native_index").fetchall(),[(0,),(3,)])
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(),("ok",))
if __name__=="__main__":unittest.main()
