// Wind of one territory at the three heights that meet the 5 % criterion, over its archived relief. Metres, east and north.
export const SPEEDUP = 10;
const RAMP = [[43, 72, 190], [38, 140, 210], [60, 200, 160], [190, 222, 80], [255, 214, 64]];
export const colour = k => {
  const t = Math.max(0, Math.min(1, k)) * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(t));
  return `rgb(${RAMP[i].map((a, n) => Math.round(a + (RAMP[i + 1][n] - a) * (t - i))).join(',')})`;
};
/** Where the wind comes from, in degrees from north. */
export const origin = (u, v) => (Math.atan2(-u, -v) * 180 / Math.PI + 360) % 360;
export const cardinal = deg => ['norte', 'noreste', 'este', 'sureste', 'sur', 'suroeste', 'oeste', 'noroeste'][Math.round(deg / 45) % 8];

/** Wind [u, v, w] at a point: the four nearest cells weighted by distance, only with cells inside the territory. */
export function sampler(D, height) {
  const index = new Map(D.cells.map((c, n) => [c, n])), W = D.winds[height].uvw;
  return (x, y) => {
    const a = x / D.dx_m - .5, b = y / D.dx_m - .5, i = Math.floor(a), j = Math.floor(b);
    if (!index.has(Math.floor(y / D.dx_m) * D.nx + Math.floor(x / D.dx_m))) return null;
    let total = 0; const out = [0, 0, 0];
    for (const [p, q] of [[i, j], [i + 1, j], [i, j + 1], [i + 1, j + 1]]) {
      const n = p < 0 || p >= D.nx ? undefined : index.get(q * D.nx + p);
      if (n === undefined) continue;
      const k = (1 - Math.abs(a - p)) * (1 - Math.abs(b - q));
      total += k; for (let c = 0; c < 3; c++) out[c] += k * W[c][n];
    }
    return total ? out.map(v => v / total) : null;
  };
}
/** Relief at a point, interpolated in its triangle; null outside the mesh. */
export function ground({vertices: V, faces: F}) {
  return (x, y) => {
    for (const f of F) {
      const [a, b, c] = f.map(k => V[k]), d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
      if (!d) continue;
      const u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d, v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d;
      if (u >= -1e-6 && v >= -1e-6 && u + v <= 1 + 1e-6) return u * a[2] + v * b[2] + (1 - u - v) * c[2];
    }
    return null;
  };
}

function start(D) {
  const $ = id => document.getElementById(id), es = (v, d) => v.toLocaleString('es', {minimumFractionDigits: d, maximumFractionDigits: d});
  const canvas = $('view'), ctx = canvas.getContext('2d'), R = D.relief, V = R.vertices, top = Math.ceil(2 * Math.max(...Object.values(D.winds).map(w => w.max_m_s))) / 2;
  const xs = V.map(v => v[0]), ys = V.map(v => v[1]), cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2, low = Math.min(...V.map(v => v[2]));
  const heightAt = ground(R), palette = {10: [44, 92, 56], 20: [96, 112, 66], 30: [112, 132, 78], 40: [138, 130, 80], 50: [118, 116, 112], 60: [132, 118, 96], 80: [32, 78, 108], 90: [62, 108, 98], 95: [32, 86, 66]};
  // The triangulation leaves triangles without area, which would only draw a loose line.
  const solid = R.faces.map((f, i) => i).filter(i => { const [a, b, c] = R.faces[i].map(k => V[k]); return Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) > 1; });
  const view = {yaw: -.5, pitch: .75, zoom: 1};
  let W = 0, H = 0, scale = 1, offset = 0, turned = false, height = Object.keys(D.winds)[0], at, particles = [], last = 0, playing = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  // The relief is looked up once per cell: the territory does not change while the particles move.
  const cell = new Map(D.cells.map(c => { const i = c % D.nx, j = Math.floor(c / D.nx); return [c, heightAt((i + .5) * D.dx_m, (j + .5) * D.dx_m)]; }));
  const floor = (x, y) => cell.get(Math.floor(y / D.dx_m) * D.nx + Math.floor(x / D.dx_m)) ?? null;
  const project = (x, y, z) => {
    x -= cx; y -= cy; z -= low;
    const a = x * Math.cos(view.yaw) - y * Math.sin(view.yaw), b = x * Math.sin(view.yaw) + y * Math.cos(view.yaw);
    return [W / 2 + a * scale, H / 2 + offset - (b * Math.sin(view.pitch) + z * Math.cos(view.pitch)) * scale, b];
  };
  // The whole territory, with room for the wind above it, fits the panel from any angle.
  const fit = () => {
    scale = 1; offset = 0;
    const p = V.flatMap(v => [project(...v), project(v[0], v[1], v[2] + 60)]), a = Math.max(...p.map(q => Math.abs(q[0] - W / 2))), b = p.map(q => q[1] - H / 2), min = Math.min(...b), max = Math.max(...b);
    scale = Math.min((W / 2 - 16) / a, (H - 40) / (max - min)) * view.zoom; offset = -(min + max) / 2 * scale;
  };
  // Until the reader turns it, the long side of the territory follows the long side of the panel.
  const sum = f => V.reduce((s, v) => s + f(v[0] - cx, v[1] - cy), 0), axis = Math.atan2(2 * sum((x, y) => x * y), sum((x, y) => x * x - y * y)) / 2;
  const face = () => { if (!turned) { const k = (W > H ? 0 : Math.PI / 2) - axis; view.yaw = k - Math.PI * Math.round(k / Math.PI); } };
  const seed = age => {
    for (let n = 0; n < 60; n++) {
      const c = D.cells[Math.floor(Math.random() * D.cells.length)], x = (c % D.nx + Math.random()) * D.dx_m, y = (Math.floor(c / D.nx) + Math.random()) * D.dx_m, z = floor(x, y);
      if (z !== null) return {x, y, z, age, trail: []};
    }
    return null;
  };
  const advance = (p, dt) => {
    const w = at(p.x, p.y);
    p.age += dt;
    if (!w || p.age > 9) return false;
    const x = p.x + w[0] * dt * SPEEDUP, y = p.y + w[1] * dt * SPEEDUP, z = floor(x, y);
    if (z === null) return false;
    p.trail.push([p.x, p.y, p.z]); if (p.trail.length > 26) p.trail.shift();
    p.speed = Math.hypot(...w); p.x = x; p.y = y; p.z += (z - p.z) * .25;
    return true;
  };
  const fill = () => {
    particles = Array.from({length: 420}, () => seed(Math.random() * 8)).filter(Boolean);
    for (let n = 0; n < 26; n++) step(1 / 30);
  };
  const step = dt => { particles = particles.map(p => advance(p, dt) ? p : seed(0)).filter(Boolean); };
  const line = (points, style, width) => { ctx.strokeStyle = style; ctx.lineWidth = width; ctx.beginPath(); points.forEach((p, i) => ctx[i ? 'lineTo' : 'moveTo'](p[0], p[1])); ctx.stroke(); };
  function draw() {
    fit();
    ctx.fillStyle = '#0b131b'; ctx.fillRect(0, 0, W, H);
    const P = V.map(v => project(...v));
    solid.map(i => [i, R.faces[i].reduce((s, k) => s + P[k][2], 0)]).sort((a, b) => b[1] - a[1]).forEach(([i]) => {
      const f = R.faces[i], n = R.normals[i], light = .55 + .6 * Math.max(0, -.48 * n[0] - .61 * n[1] + .63 * n[2]);
      ctx.fillStyle = ctx.strokeStyle = `rgb(${(palette[R.classes[i]] || [100, 112, 90]).map(c => Math.min(255, Math.round(c * light))).join(',')})`;
      ctx.lineWidth = .7; ctx.beginPath(); f.forEach((k, m) => ctx[m ? 'lineTo' : 'moveTo'](P[k][0], P[k][1])); ctx.closePath(); ctx.fill(); ctx.stroke();
    });
    for (const b of R.boundaries) line(b.map(v => project(...v)), '#ffc875', 1.5);
    ctx.lineCap = 'round';
    for (const p of particles) {
      if (!p.trail.length) continue;
      const lift = Number(height), q = [...p.trail, [p.x, p.y, p.z]].map(v => project(v[0], v[1], v[2] + lift));
      line(q, colour(p.speed / top), 1.7);
      ctx.fillStyle = colour(p.speed / top + .12); ctx.beginPath(); ctx.arc(...q.at(-1).slice(0, 2), 1.6, 0, 7); ctx.fill();
    }
    // North and scale are drawn on the ground plane of the same projection.
    const o = project(cx, cy, low), n = project(cx, cy + 100, low), length = Math.hypot(n[0] - o[0], n[1] - o[1]) || 1, d = [(n[0] - o[0]) / length * 26, (n[1] - o[1]) / length * 26];
    const c = [W - 44, 48]; line([[c[0] - d[0] * .6, c[1] - d[1] * .6], [c[0] + d[0] * .6, c[1] + d[1] * .6]], '#e4edf2', 2);
    ctx.fillStyle = '#e4edf2'; ctx.font = '700 13px Consolas,monospace'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText('N', c[0] + d[0], c[1] + d[1]);
    const bar = 100 * scale; line([[14, H - 14], [14 + bar, H - 14]], '#e4edf2', 2); ctx.textAlign = 'left'; ctx.fillText('100 m', 14, H - 26);
  }
  function loop(now) {
    const dt = Math.min(.05, (now - last) / 1000); last = now;
    if (playing) { step(dt); draw(); }
    requestAnimationFrame(loop);
  }
  const resize = () => { const r = canvas.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2); W = r.width; H = r.height; canvas.width = Math.round(W * d); canvas.height = Math.round(H * d); ctx.setTransform(d, 0, 0, d, 0, 0); face(); draw(); };
  const choose = h => {
    height = h; at = sampler(D, h); fill();
    for (const b of $('heights').children) { b.classList.toggle('active', b.dataset.h === h); b.setAttribute('aria-pressed', String(b.dataset.h === h)); }
    for (const r of $('rows').children) r.classList.toggle('on', r.dataset.h === h);
    draw();
  };
  const zoom = k => { view.zoom = Math.max(.5, Math.min(5, view.zoom * k)); draw(); };
  const label = () => { $('play').textContent = playing ? 'Pausar' : 'Reproducir'; };

  for (const [h, w] of Object.entries(D.winds)) {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.h = h; b.textContent = h + ' m'; b.onclick = () => choose(h); $('heights').append(b);
    const r = document.createElement('tr'); r.dataset.h = h;
    for (const t of [h + ' m', es(w.mean_m_s, 1), es(w.min_m_s, 1), es(w.max_m_s, 1), es(100 * w.mesh_difference, 1) + ' %']) { const c = document.createElement('td'); c.textContent = t; r.append(c); }
    $('rows').append(r);
  }
  const when = new Date(D.weather.stamp_ms).toLocaleString('es', {timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit'});
  const from = origin(D.weather.u10, D.weather.v10), names = {precipitation: 'precipitación', rain_column: 'columna de lluvia', water_velocity: 'velocidad del agua', water_depth: 'profundidad del agua'}, sites = {'PA-ANCON-01': 'Cerro Ancón', 'PA-PNM-01': 'Parque Natural Metropolitano'};
  $('scope').textContent = `Simulación de ${D.seconds} segundos con el tiempo del ${when} UTC. No es un pronóstico y no se ha comparado con mediciones.`;
  const note = (text, warn) => { const p = document.createElement('p'); p.textContent = text; if (warn) p.className = 'warn'; $('notes').append(p); };
  note('La lluvia y el agua no se muestran porque su cálculo aún no cumple el criterio del 5 %: ' + Object.entries(D.not_shown).map(([k, v]) => `${names[k] || k} ${es(100 * v, 1)} %`).join(', ') + '.', true);
  note(`«Dif. entre mallas» compara la malla de ${es(D.compared_dz_m, 2)} m con la de ${es(D.dz_m, 2)} m de alto. Si es del 5 % o menos, el resultado casi no depende de la malla. No indica cuánto se parece al viento real.`);
  note(`Viento de entrada: ERA5, ${es(Math.hypot(D.weather.u10, D.weather.v10), 1)} m/s a 10 m, desde el ${cardinal(from)}${D.weather.local ? '' : ', tomado de la celda cercana de ' + (sites[D.weather.reference] || D.weather.reference)}.`);
  note(`Celdas de ${D.dx_m} m de lado. Relieve Copernicus de 30 m, sin exagerar: desnivel de ${es(R.summary.relief_m, 1)} m. No incluye los edificios.`);
  $('run').href = `https://github.com/${D.source.repository}/actions/runs/${D.source.run}`;
  $('top').textContent = `${es(top, 1)} m/s`; $('bar').style.background = `linear-gradient(90deg,${RAMP.map(c => `rgb(${c})`).join(',')})`;
  $('play').onclick = () => { playing = !playing; label(); }; $('closer').onclick = () => zoom(1.25); $('farther').onclick = () => zoom(.8);
  $('reset').onclick = () => { Object.assign(view, {pitch: .75, zoom: 1}); turned = false; face(); draw(); };
  let drag = null;
  canvas.onpointerdown = e => { canvas.setPointerCapture(e.pointerId); drag = [e.clientX, e.clientY]; };
  canvas.onpointermove = e => { if (!drag) return; turned = true; view.yaw += (e.clientX - drag[0]) * .007; view.pitch = Math.max(.15, Math.min(1.5, view.pitch + (e.clientY - drag[1]) * .005)); drag = [e.clientX, e.clientY]; draw(); };
  canvas.onpointerup = canvas.onpointercancel = () => { drag = null; };
  canvas.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(-e.deltaY * .001)); }, {passive: false});
  label(); choose(height); new ResizeObserver(resize).observe(canvas); resize(); requestAnimationFrame(t => { last = t; loop(t); });
  window.windState = () => ({height, playing, particles: particles.length, yaw: view.yaw, zoom: view.zoom, first: particles[0] && [particles[0].x, particles[0].y]});
}

if (typeof document !== 'undefined') {
  fetch('viento-biomuseo.json').then(r => { if (!r.ok) throw Error('HTTP ' + r.status); return r.json(); }).then(start)
    .catch(e => { document.getElementById('scope').textContent = 'No se pudieron cargar los datos del viento: ' + e.message; });
}
