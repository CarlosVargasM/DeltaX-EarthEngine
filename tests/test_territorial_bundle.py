import unittest
import numpy as np
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rasterio.warp import transform_geom
from engine.territorial_bundle import clip_tiff,polygon
class BundleTests(unittest.TestCase):
    def test_clip_and_png(self):
        with MemoryFile() as m:
            with m.open(driver="GTiff",width=2,height=2,count=1,dtype="uint16",crs="EPSG:32616",transform=from_origin(500000,1000000,10,10)) as d:d.write(np.array([[1,2],[3,4]],dtype="uint16"),1)
            raw=m.read()
        g=transform_geom("EPSG:32616","EPSG:4326",{"type":"Polygon","coordinates":[[(500000,999990),(500010,999990),(500010,1000000),(500000,1000000),(500000,999990)]]})
        t,p,w,c,r=clip_tiff(raw,g,0,4)
        self.assertEqual(r["statistics"][0]["valid_count"],1)
        self.assertEqual(r["statistics"][0]["mean"],1)
        self.assertTrue(p.startswith(b"\x89PNG"))
        self.assertEqual(len(w.splitlines()),6)
