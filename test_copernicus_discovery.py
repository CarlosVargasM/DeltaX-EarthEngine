import unittest
from types import SimpleNamespace
from engine.copernicus_discovery import discover
class Fake:
    def discover(self,**kwargs):
        self.kwargs=kwargs
        return [SimpleNamespace(id="era5",title="ERA5",service="C3S")]
class TestDiscovery(unittest.TestCase):
    def test_catalog_only(self):
        backend=Fake()
        r=discover("temperature","c3s",backend=backend)
        self.assertEqual(backend.kwargs,{"keyword":"temperature","services":["C3S"]})
        self.assertEqual(r["status"],"catalogue_only")
        self.assertEqual(r["results"],[{"id":"era5","title":"ERA5","service":"C3S"}])
    def test_invalid(self):
        with self.assertRaises(ValueError):discover("","c3s",backend=Fake())
        with self.assertRaises(ValueError):discover("rain","other",backend=Fake())
if __name__=="__main__":unittest.main()
