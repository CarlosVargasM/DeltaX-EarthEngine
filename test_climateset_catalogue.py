import unittest
from engine.climateset_catalogue import URL, check_catalogue


class ClimateSETCatalogue(unittest.TestCase):
    def test_no_match(self):
        r = check_catalogue(lambda _: {"collections": [{"id": "era5", "title": "Reanalysis"}], "links": []})
        self.assertEqual(r["status"], "no_matching_collection_in_catalogue")
        self.assertFalse(r["data_downloaded"])

    def test_candidate_on_second_page(self):
        first = {"collections": [{"id": "other"}], "links": [{"rel": "next", "href": URL + "?page=2"}]}
        second = {"collections": [{"id": "climateset-fixture", "title": "Synthetic test"}], "links": []}
        r = check_catalogue(lambda u: first if u == URL else second)
        self.assertEqual(r["status"], "candidate_requires_validation")
        self.assertEqual(r["collections_scanned"], 2)
        self.assertEqual(r["pages"], 2)

    def test_more_than_100_pages_are_followed(self):
        def page(url):
            n = int(url.split("page=")[1]) if "page=" in url else 1
            links = [{"rel": "next", "href": f"{URL}?page={n + 1}"}] if n < 130 else []
            return {"collections": [{"id": f"c{n}"}], "links": links}
        r = check_catalogue(page)
        self.assertEqual((r["pages"], r["collections_scanned"]), (130, 130))

    def test_failure_is_not_absence(self):
        for response in [{}, {"collections": []}, {"collections": [{"id": "test"}], "links": [{"rel": "next", "href": "https://example.org/"}]}]:
            with self.assertRaises(ValueError):
                check_catalogue(lambda _: response)


if __name__ == "__main__":
    unittest.main()
