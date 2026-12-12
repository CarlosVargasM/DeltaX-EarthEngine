# DeltaX GeoNeMo — shared integration (experimental)
This is an MCP adapter, not an installed NVIDIA engine. It is shared infrastructure for DeltaX applications. No application on main is changed.

## Test
Node.js 20+: `node integrations/geonemo/test.mjs` (no external dependencies).
Executed 14 assertions in a JS runtime with synthetic MCP responses. No live server or actual satellite pixels were processed.

## Connect to actual GeoNeMo
Install NVIDIA's upstream toolkit: https://nvidia.github.io/GeoNeMo/get-started/install.html
Start the local stack: https://nvidia.github.io/GeoNeMo/deploy/local-stack.html
Use a properly configured MCP client session (HTTP or stdio scoped to your corpus); the adapter expects its JavaScript callTool interface. For the official example pipeline follow https://nvidia.github.io/GeoNeMo/get-started/similar-chips.html. GPU CUDA 13, Docker and cuGeo access are needed for the documented Clay workflow.
Pass the authenticated, initialized session to createGeoNeMoAdapter(session). Use collections(), searchScenes(), scene(), corpora(), similar(), readFinding().
No automatic publishing to GKB: candidate results must be reviewed before writing findings.

## Acceptance test — San Carlos Dos
Use existing verified 10 ha polygon and real Sentinel-2 L2A imagery, never invented coordinates. Compare one known parcel to other verified parcels; retain source ID, date, geometry, scores and imagery. Test on ten independently verified parcels and record precision at k, false positives and cloud coverage within parcel. A 128px chip at 10 m spans about 164 ha, so use parcel masking or a validated finer-scale approach rather than treating the entire chip as the parcel. Compare to existing MRV separately; do not infer CO2 from similarity. The actual agricultural test is blocked until the server and imagery are available.

## Scope
Catalog and similarity retrieval only, with read-only GKB. No automatic agronomic classification, carbon accounting, alerting or financial decisions. No application deployed. Production integration and live tests pending.
