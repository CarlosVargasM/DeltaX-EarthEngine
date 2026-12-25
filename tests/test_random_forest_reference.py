"""The Random Forest reference uses every scene of its time window. Earth Engine is replaced by a recorder."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pilots'))


class ReferenceSceneTest(unittest.TestCase):
    def test_every_scene_of_the_window_reaches_the_median(self):
        ee = mock.MagicMock()
        window = ee.ImageCollection.return_value.filterBounds.return_value.filterDate.return_value
        sample = window.map.return_value.median.return_value.addBands.return_value.addBands.return_value.stratifiedSample.return_value
        sample.filter.return_value.aggregate_histogram.return_value.getInfo.return_value = {}
        monthly = {'months': [{'month': '2026-01', 'status': 'calculated', 'date': '2026-01-15', 'scene_id': 'fixture'}]}
        before = os.getcwd()
        with mock.patch.dict(sys.modules, {'ee': ee}), tempfile.TemporaryDirectory() as folder:
            sys.modules.pop('random_forest_parallel', None)
            import random_forest_parallel as rf
            os.chdir(folder)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rf.run(mock.MagicMock(), None, monthly, None)
                report = json.loads(Path('rf-parallel/parallel-results.json').read_text())
            finally:
                os.chdir(before)
                sys.modules.pop('random_forest_parallel', None)
        ee.ImageCollection.return_value.filterBounds.return_value.filterDate.assert_called_once_with('2025-12-31', '2026-01-31')
        window.map.assert_called_once_with(rf.features)
        self.assertFalse([c for c in ee.mock_calls if '.limit' in c[0]])
        # Without training samples nothing is classified and no result is invented.
        self.assertEqual((report['status'], report['reason'], report['months']), ('error', 'Insufficient training classes', []))


if __name__ == '__main__':
    unittest.main()
