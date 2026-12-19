import sqlite3,unittest
from engine.soil_ecology import profile_url,summarize,SOURCES
class SoilTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE observation(territory,source,band,valid,value)")
    def insert(self,source,values):
        self.db.executemany("INSERT INTO observation VALUES ('SV-05',?,'b30',?,?)",[(source,1,v) for v in values])
    def test_ph(self):
        self.insert("olm_ph",[50,70]);self.assertEqual(summarize(self.db,"SV-05","olm_ph","b30")["mean"],6)
    def test_soc(self):
        self.insert("olm_soc",[2,4]);self.assertEqual(summarize(self.db,"SV-05","olm_soc","b30")["mean"],15)
    def test_density(self):
        self.insert("olm_density",[120]);self.assertEqual(summarize(self.db,"SV-05","olm_density","b30")["mean"],1200)
    def test_mode(self):
        self.insert("olm_texture",[7,2,7]);self.assertEqual(summarize(self.db,"SV-05","olm_texture","b30")["mode"],7)
    def test_nodata(self):
        self.assertEqual(summarize(self.db,"SV-05","olm_clay","b30")["status"],"no_data")
    def test_coordinates(self):
        self.assertIn("lat=13",profile_url(13,-89))
        for lat,lon in [(91,0),(0,181),(float("nan"),0)]:
            with self.assertRaises(ValueError):profile_url(lat,lon)
if __name__=="__main__":unittest.main()
