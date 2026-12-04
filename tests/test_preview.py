import unittest
from unittest.mock import MagicMock
from engine.preview import parameters, render, fetch_png
B=(-89.21,13.69,-89.19,13.71)
D="COPERNICUS/S2_SR_HARMONIZED"
class PreviewTest(unittest.TestCase):
    def test_single(self):
        self.assertEqual(parameters(B,["B8"],0,3000)["format"],"png")
    def test_invalid(self):
        for bands,low,high in [([],0,1),(["B1","B2"],0,1),(["B1"],1,0)]:
            with self.assertRaises(ValueError):
                parameters(B,bands,low,high)
    def test_rgb(self):
        ee=MagicMock()
        ee.Image.return_value.bandNames.return_value.getInfo.return_value=["B4","B3","B2"]
        ee.Image.return_value.getThumbURL.return_value="synthetic-url"
        result=render(ee,D,D+"/fixture",B,["B4","B3","B2"],0,3000,download=lambda _:b"synthetic")
        self.assertEqual(result,b"synthetic")
        self.assertEqual(ee.Image.return_value.getThumbURL.call_args.args[0]["bands"],["B4","B3","B2"])
    def test_foreign_image(self):
        with self.assertRaises(ValueError):
            render(MagicMock(),D,"other/image",B,["B4"],0,1)
    def test_untrusted_host(self):
        with self.assertRaises(ValueError):
            fetch_png("https://example.org/image.png")
