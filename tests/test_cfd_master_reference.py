"""The CFD reader depends on its own cooperative, never on the size of the master."""
import ast
import hashlib
import json
import math
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'cfd' / 'run_geographic_pilot.py'


def reader(rows, geometry, ident='SV-05'):
    class Response:
        def __init__(self, value):
            self.content = json.dumps(value).encode()

        def raise_for_status(self):
            pass

        def json(self):
            return json.loads(self.content)

    class Requests:
        @staticmethod
        def get(url, timeout):
            return Response(geometry if 'Geometries' in url else rows)

    names = {'MASTER_URL', 'COOPERATIVE_ID'}
    parts = [node for node in ast.parse(SOURCE.read_text(encoding='utf-8')).body
             if (isinstance(node, ast.FunctionDef) and node.name == 'master_reference')
             or (isinstance(node, ast.Assign) and any(getattr(t, 'id', None) in names for t in node.targets))]
    scope = {'requests': Requests, 'hashlib': hashlib, 'math': math}
    exec(compile(ast.Module(body=parts, type_ignores=[]), str(SOURCE), 'exec'), scope)
    scope['COOPERATIVE_ID'] = ident
    return scope['master_reference']


def master(count):
    rows = [{'id': f'SV-{i:02d}', 'reported_area_ha': i} for i in range(1, count + 1)]
    geometry = {'cooperatives': {r['id']: {'cooperative_id': r['id'], 'target_ha': r['reported_area_ha'],
                                           'reference': {'lat': 13.5, 'lon': -88.5}} for r in rows}}
    return rows, geometry


class MasterReferenceTest(unittest.TestCase):
    def test_any_master_size(self):
        for count in (5, 25, 28, 400):
            with self.subTest(count=count):
                rows, geometry = master(count)
                for ident in (rows[0]['id'], rows[-1]['id']):
                    self.assertEqual(reader(rows, geometry, ident)()[:2], (13.5, -88.5))

    def test_missing_or_duplicated_cooperative_is_rejected(self):
        rows, geometry = master(28)
        for broken in (rows[:4], rows + [rows[4]], {}):
            with self.subTest(size=len(broken)), self.assertRaises(ValueError):
                reader(broken, geometry)()


if __name__ == '__main__':
    unittest.main()
