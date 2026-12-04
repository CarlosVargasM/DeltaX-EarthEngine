import unittest
from engine.catalog import ROOT, providers, datasets, describe, trusted

P = ROOT.replace("catalog.json", "TEST/catalog.json")
D = P.replace("catalog.json", "test.json")

class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.docs = {
            ROOT: {"links": [{"rel": "child", "title": "TEST", "href": P}]},
            P: {"links": [{"rel": "child", "href": D}, {"rel": "child", "href": D}]},
            D: {"id": "TEST/X", "title": "Synthetic fixture", "gee:type": "image_collection",
                "summaries": {"eo:bands": [{"name": "B1", "gsd": 10}]}}
        }
    def test_providers(self):
        self.assertEqual(providers(self.docs.__getitem__), [("TEST", P)])
    def test_dedup(self):
        self.assertEqual(len(datasets("TEST", self.docs.__getitem__)), 1)
    def test_describe(self):
        d = describe(D, self.docs.__getitem__)
        self.assertEqual(d["bands"][0]["name"], "B1")
        self.assertIsNone(d["extent"])
    def test_unknown(self):
        with self.assertRaises(ValueError):
            datasets("UNKNOWN", self.docs.__getitem__)
    def test_untrusted(self):
        with self.assertRaises(ValueError):
            trusted("https://example.org/catalog.json")

if __name__ == "__main__":
    unittest.main()
