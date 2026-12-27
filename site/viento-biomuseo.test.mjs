import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {cardinal, ground, origin, sampler} from './viento-biomuseo.mjs';

const D = JSON.parse(readFileSync(new URL('./viento-biomuseo.json', import.meta.url)));

test('only wind that meets the criterion is published', () => {
  assert.equal(D.threshold, .05);
  assert.deepEqual(Object.keys(D.winds), ['10', '30', '60']);
  for (const w of Object.values(D.winds)) { assert.ok(w.mesh_difference <= .05); assert.equal(w.uvw.length, 3); for (const c of w.uvw) assert.equal(c.length, D.cells.length); }
  for (const key of ['rain', 'water', 'precipitation', 'depth']) assert.ok(!(key in D));
  assert.equal(D.physical_validation, false);
});
test('a cell centre returns its own wind and the outside returns none', () => {
  const n = 500, c = D.cells[n], at = sampler(D, '30');
  at((c % D.nx + .5) * D.dx_m, (Math.floor(c / D.nx) + .5) * D.dx_m).forEach((v, k) => assert.ok(Math.abs(v - D.winds['30'].uvw[k][n]) < 1e-9));
  assert.equal(at(-50, -50), null);
});
test('the relief keeps the height of its vertices', () => {
  const v = D.relief.vertices[D.relief.faces[10][0]];
  assert.ok(Math.abs(ground(D.relief)(v[0], v[1]) - v[2]) < 1e-6);
});
test('the direction is the one the wind comes from', () => {
  assert.equal(origin(0, -1), 0); assert.equal(cardinal(origin(0, -1)), 'norte');
  assert.equal(origin(-1, 0), 90); assert.equal(cardinal(origin(-1, 0)), 'este'); assert.equal(cardinal(350), 'norte');
});
