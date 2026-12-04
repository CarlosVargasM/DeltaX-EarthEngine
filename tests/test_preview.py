import unittest
from unittest.mock import MagicMock
from engine.preview import parameters,render
from engine.pixel_grid import preview_grid
B=(-89.21,13.69,-89.19,13.71)
D="COPERNICUS/S2_SR_HARMONIZED"
class PreviewTest(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(preview_grid(B,768)["dimensions"]["height"],768)
    def test_invalid(self):
        for bands,low,high in [([],0,1),(["B1","B2"],0,1),(["B1"],1,0)]:
            with self.assertRaises(ValueError):
                parameters(B,bands,low,high)
    def test_rgb(self):
        ee=MagicMock()
        ee.Image.return_value.bandNames.return_value.getInfo.return_value=["B4","B3","B2"]
        ee.data.computePixels.return_value=b"\x89PNG\r\n\x1a\nfixture"
        self.assertTrue(render(ee,D,D+"/fixture",B,["B4","B3","B2"],0,3000).startswith(b"\x89PNG"))
        self.assertEqual(ee.data.computePixels.call_args.args[0]["fileFormat"],"PNG")
    def test_foreign_image(self):
        with self.assertRaises(ValueError):
            render(MagicMock(),D,"other/image",B,["B4"],0,1)
