"""Cells of the airborne LiDAR summary. No network."""
import sys
import unittest
from pathlib import Path

import numpy as np
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from airborne_lidar import summarize


class CellTests(unittest.TestCase):
    def test_only_measured_cells_inside_the_territory_are_written(self):
        ground = np.full((40, 40), 50.0)
        canopy = np.tile(np.arange(40.0), (40, 1))
        inside = np.ones((40, 40), bool)
        inside[:20, 20:] = False
        ground[20:32, :20] = np.nan
        cells, valid = summarize(ground, canopy, inside, from_origin(1000, 2000, .5, .5))
        self.assertEqual([(c[0], c[1]) for c in cells], [(1005, 1995), (1015, 1985)])
        self.assertEqual(cells[0][2:4], [50.0, 9.5])
        self.assertEqual(int(valid.sum()), 400 + 160 + 400)

    def test_cell_must_match_the_pixels(self):
        with self.assertRaises(ValueError):
            summarize(np.ones((4, 4)), np.ones((4, 4)), np.ones((4, 4), bool), from_origin(0, 0, 3, 3))


if __name__ == "__main__":
    unittest.main()
