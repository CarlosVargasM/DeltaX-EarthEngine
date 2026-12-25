import unittest
from unittest.mock import MagicMock
from engine.geotiff import options,export
D="COPERNICUS/S2_SR_HARMONIZED"
I=D+"/fixture"
B=(-89.21,13.69,-89.19,13.71)
class ExportTest(unittest.TestCase):
    def test_options(self):
        p=options(D,I,B,["B4"],10)
        self.assertEqual(p["fileFormat"],"GEO_TIFF")
        self.assertEqual(p["grid"]["crsCode"],"EPSG:32616")
    def test_size(self):
        p=options(D,I,(-90,13,-89,14),["B4"],1)
        self.assertGreater(p["grid"]["dimensions"]["width"],10000)
    def test_invalid(self):
        for image,bands,scale in [("other/id",["B4"],10),(I,[],10),(I,["B4"],0)]:
            with self.assertRaises(ValueError):
                options(D,image,B,bands,scale)
    def test_bad_response(self):
        ee=MagicMock()
        ee.Image.return_value.bandNames.return_value.getInfo.return_value=["B4"]
        ee.data.computePixels.return_value=b"invalid"
        with self.assertRaises(ValueError):
            export(ee,D,I,B,["B4"],10)
