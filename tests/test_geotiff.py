import unittest
from unittest.mock import MagicMock
from engine.geotiff import options,export,fetch_tiff
D="COPERNICUS/S2_SR_HARMONIZED"
I=D+"/fixture"
B=(-89.21,13.69,-89.19,13.71)
class ExportTest(unittest.TestCase):
    def test_options(self):
        self.assertEqual(options(D,I,B,["B4"],10)["format"],"GEO_TIFF")
    def test_size(self):
        with self.assertRaises(ValueError):
            options(D,I,(-90,13,-89,14),["B4"],1)
    def test_invalid(self):
        for image,bands,scale in [("other/id",["B4"],10),(I,[],10),(I,["B4"],0)]:
            with self.assertRaises(ValueError):
                options(D,image,B,bands,scale)
    def test_download(self):
        ee=MagicMock()
        ee.Image.return_value.bandNames.return_value.getInfo.return_value=["B4"]
        ee.Image.return_value.select.return_value.clip.return_value.getDownloadURL.return_value="fixture"
        self.assertEqual(export(ee,D,I,B,["B4"],10,download=lambda _:b"fixture"),b"fixture")
    def test_untrusted(self):
        with self.assertRaises(ValueError):
            fetch_tiff("https://example.org/test.tif")
