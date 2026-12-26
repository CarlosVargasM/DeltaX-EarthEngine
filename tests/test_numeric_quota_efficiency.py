"""Offline regression of native-grid numerical extraction: no Earth Engine credentials or requests."""
import contextlib
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import unittest
from unittest import mock

import ee
import numpy as np
from affine import Affine
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import transform
from shapely.prepared import prep

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pilots"))
import panama_numeric as engine

CRS="EPSG:4326"
A=Affine(.001,0,0,0,.001,0)
B=Affine(.002,0,0,0,.002,0)
GEOM=MultiPolygon([box(.0011,.0011,.0032,.0032),box(.2571,.0011,.2592,.0032)])
SPECS={"red":(A,1,np.int16),"nir":(A,2,np.float32),"qa":(A,3,np.uint8),"coarse":(B,4,np.float64)}

class Projection:
    def __init__(self,transform): self.affine=transform
    def getInfo(self): return {"crs":CRS,"transform":list(self.affine)[:6]}

class Image:
    def __init__(self,fields=None,counter=None):
        self.fields=fields if fields is not None else [(b,False,b) for b in SPECS]
        self.counter=counter if counter is not None else []
    def select(self,bands): return Image([(b,m,a) for b,m,a in self.fields if b in bands],self.counter)
    def projection(self):
        self.counter.append(self.fields[0][0])
        return Projection(SPECS[self.fields[0][0]][0])
    def unmask(self,*args): return self
    def rename(self,name):
        b,m,_=self.fields[0]
        return Image([(b,m,name)],self.counter)
    def mask(self): return Image([(b,True,a) for b,_,a in self.fields],self.counter)
    def addBands(self,other): return Image(self.fields+other.fields,self.counter)

def sample(b,c,r,mask):
    _,n,dtype=SPECS[b]
    valid=(c+r+n)%5!=0
    if mask: return np.uint8(valid)
    return dtype((c*3+r+n)%101 if valid else 0)

class FakePixels:
    def __init__(self,fail=None): self.calls=[];self.fail=fail
    def __call__(self,request):
        fields=request["expression"].fields
        self.calls.append(fields)
        if self.fail: self.fail(fields,len(self.calls))
        grid=request["grid"]
        aff=grid["affineTransform"]
        a=Affine(aff["scaleX"],aff["shearX"],aff["translateX"],aff["shearY"],aff["scaleY"],aff["translateY"])
        w,h=grid["dimensions"]["width"],grid["dimensions"]["height"]
        assert grid["crsCode"]==CRS
        out=np.zeros((h,w),dtype=[(alias,np.uint8 if ismask else SPECS[b][2]) for b,ismask,alias in fields])
        for b,ismask,alias in fields:
            native=SPECS[b][0]
            assert a.a==native.a and a.e==native.e
            x,y=map(round,(~native)*(a.c,a.f))
            for i in range(h):
                for j in range(w): out[alias][i,j]=sample(b,x+j,y+i,ismask)
        return out

def expected_rows(tid,geom,bands):
    """Independent reference: legacy all-cell polygon intersection, one native grid per band."""
    rows=[]
    for b in bands:
        a=SPECS[b][0]
        gid=hashlib.sha256(json.dumps([CRS,list(a)[:6]]).encode()).hexdigest()
        pix=transform(lambda x,y:(~a)*(x,y),geom)
        x0,y0,x1,y1=pix.bounds
        pg=prep(pix)
        for r in range(math.floor(y0),math.ceil(y1)):
            for c in range(math.floor(x0),math.ceil(x1)):
                cell=Polygon([(c,r),(c+1,r),(c+1,r+1),(c,r+1)])
                if pg.intersects(cell):
                    valid=int(sample(b,c,r,True))
                    v=sample(b,c,r,False).item()
                    rows.append((tid,"sentinel","scene",b,gid,c,r,v if valid else None,valid))
    return sorted(rows)

def actual_rows(db):
    return sorted(db.execute("SELECT * FROM observation").fetchall())

class QuotaEfficiency(unittest.TestCase):
    def setUp(self):
        self.db=engine.db_open(":memory:")
        self.addCleanup(self.db.close)
        self.image=Image()
        self.tags=mock.patch.object(ee.data,"setWorkloadTag").start()
        self.addCleanup(mock.patch.stopall)
        self.out=contextlib.redirect_stdout(io.StringIO())
        self.out.__enter__()
        self.addCleanup(self.out.__exit__,None,None,None)

    def test_native_values_masks_grid_and_types_identical(self):
        pixels=FakePixels()
        with mock.patch.object(ee.data,"computePixels",pixels):
            self.assertEqual(engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,list(SPECS)),0)
        self.assertEqual(actual_rows(self.db),expected_rows("PA-X",GEOM,list(SPECS)))
        self.assertEqual(dict(self.db.execute("SELECT band,dtype FROM variable")), {b:str(np.dtype(spec[2])) for b,spec in SPECS.items()})
        self.assertEqual(len(set(self.db.execute("SELECT grid FROM variable"))),2)
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone(),("ok",))
        self.assertEqual(self.image.counter,list(SPECS))
        # Fine grid: 2 nonempty tiles x 3 bands -> 2 requests, not 9. Coarse: 2 tiles.
        self.assertEqual(len(pixels.calls),4)
        self.assertEqual(sum(len(c)==6 for c in pixels.calls),2)
        self.assertTrue(self.tags.call_args_list)

    def test_resume_does_not_request_completed_bands(self):
        pixels=FakePixels()
        with mock.patch.object(ee.data,"computePixels",pixels):
            self.assertEqual(engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,["red"]),0)
            self.image.counter.clear();pixels.calls.clear()
            self.assertEqual(engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,["red","nir"]),0)
            self.assertEqual(self.image.counter,["nir"])
            self.assertEqual(len(pixels.calls),2)
            self.image.counter.clear();pixels.calls.clear()
            self.assertEqual(engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,["red","nir"]),0)
            self.assertEqual((self.image.counter,pixels.calls),([],[]))
        self.assertEqual(actual_rows(self.db),expected_rows("PA-X",GEOM,["red","nir"]))

    def test_quota_failure_rolls_back_pending_group_and_never_retries(self):
        with mock.patch.object(ee.data,"computePixels",FakePixels()):
            engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,["red"])
        before=actual_rows(self.db)
        def failure(fields,n):
            if n==2: raise ee.EEException("custom quota daily_eecu_usage_time exceeded")
        pixels=FakePixels(failure)
        with mock.patch.object(ee.data,"computePixels",pixels):
            with self.assertRaisesRegex(ee.EEException,"daily_eecu_usage_time"):
                engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,["red","nir","qa"])
        self.assertEqual(actual_rows(self.db),before)
        self.assertEqual(len(pixels.calls),2)
        self.assertEqual(dict(self.db.execute("SELECT band,status FROM progress")),{"red":"done","nir":"error","qa":"error"})

    def test_mixed_band_error_falls_back_without_losing_data(self):
        def failure(fields,n):
            if len(fields)>2: raise ee.EEException("mixed band request rejected")
        pixels=FakePixels(failure)
        with mock.patch.object(ee.data,"computePixels",pixels):
            self.assertEqual(engine.extract_asset(self.db,{"PA-X":GEOM},"sentinel","scene",self.image,["red","nir"]),0)
        self.assertEqual(actual_rows(self.db),expected_rows("PA-X",GEOM,["red","nir"]))
        self.assertEqual(len(pixels.calls),5)

    def test_projection_calls_reused_across_territories(self):
        pixels=FakePixels()
        with mock.patch.object(ee.data,"computePixels",pixels):
            self.assertEqual(engine.extract_asset(self.db,{"PA-X":GEOM,"SV-X":GEOM},"sentinel","scene",self.image,["red","nir"]),0)
        self.assertEqual(self.image.counter,["red","nir"])
        self.assertEqual(actual_rows(self.db),sorted(expected_rows("PA-X",GEOM,["red","nir"])+expected_rows("SV-X",GEOM,["red","nir"])))

if __name__=="__main__":
    unittest.main()
