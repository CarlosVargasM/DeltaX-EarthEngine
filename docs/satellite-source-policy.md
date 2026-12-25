# Satellite source policy

Only DeltaX-MRV and DeltaX-EarthEngine acquire and retain satellite observations for the DeltaX platform. Other projects consume the existing archives, not external satellite providers. Independent non-satellite sources remain in their owning project. Preserve user-approved territory/date/source rules, original values, quality metadata and provider restrictions. Never synthesize missing source data.

Private read-only DEM service: run `uvicorn archive_api:app` in the approved private infrastructure with fastapi, uvicorn, pyproj, shapely and affine installed, and DELTAX_EE_DEM_SQL set to a recovered native DEM SQLite archive. POST /api/satellite/elevation accepts points (lat, lon) and returns values only within stored territories and valid native cells, including source lineage. It never queries external services. Configure consumer origin/authentication in private deployment; no public URL or deployment is assumed.

For WFP/UCSB CHIRPS3 RNL rainfall, the original product must remain identified as WFP/UCSB; the archive endpoint reads only the exact native file stored under DELTAX_EE_CHIRPS3_RNL_DIR. Do not substitute CHIRPS v2 or another rainfall product. GET /api/satellite/chirps3-rnl takes day, lon, lat. This adapter requires rasterio and a mounted archive. No external fallback.

Verified source artifacts from the existing recovery run 49369615283: panama-nov2026-dem_copernicus (artifact 16797143859) and panama-nov2026-s2_l2 (16796524753). Configure DELTAX_EE_DEM_SQL and DELTAX_EE_S2_SQL with those extracted SQLite files in the private runtime. The test workflow satellite-archive-verify.yml reads only these previously recovered artifacts. Run the private service with `uvicorn archive_api:app --host 127.0.0.1 --port 8765` behind the existing authorized gateway; do not publish archive data or expose the unauthenticated API. GitHub Pages cannot host this Python service. Production deployment requires an existing private server/gateway and its real URL.

## Panama native LiDAR

GEDI, ICESat-2 ATL03/ATL08, CHMv2 and SoilGrids are authorized complementary sources (DeltaX-MRV/AGENTS.md, authorization of 2026-12-25). This supersedes the GEDI exclusion of 2026-12-16. Each remains subject to provenance, licence, real availability and quality flags; reuse the shared numerical archive before downloading, and never present missing coverage as a measurement. Historical artifacts are not modified. Existing Panama geometries, numerical storage, source lineage and separate optional map publication remain unchanged.

## Priority public LiDAR source — Panama (2026-12-16)

IGN Tommy Guardia / ANATI is the first-priority provider for Panama. Official portal: https://portal-de-datos-y-servicios-igntg-ignpanama.hub.arcgis.com/ ; national spatial services: https://www.ipde.gob.pa/geoservicios/1000/ ; institutional contact: https://ignpanama.anati.gob.pa/index.php/component/contact/contact/1 . Prioritize free original LAS/LAZ point clouds or native numerical elevation/height products derived from documented LiDAR, independently for PA-PNM-01, PA-ANCON-01 and PA-BIOMUSEO-01. Validate acquisition date, footprint, measurement provenance, licensing, actual point coverage and access before recovery; choose the closest available acquisition to 2026-12-16. Published maps, imagery, photogrammetric clouds and generic terrain models must not be represented as original LiDAR. The 2023 institutional announcement establishes receipt of LiDAR information but does not establish free access to original files or park coverage. Smithsonian and free ICESat-2 remain secondary candidates. No new download is started by this priority change.

## CHMv2 Panamá — archivo numérico central

La partición de altura de copa nativa de los tres parques se conserva de forma permanente en `data/chmv2/panama/` de EarthEngine. Los consumidores deben restaurarla con `scripts/chmv2_panama_archive.py restore`; no deben recuperar CHMv2 desde el proveedor ni depender de identificadores de ejecuciones. El manifiesto incluye la integridad y cobertura de los píxeles, y no sustituye observaciones ausentes.
