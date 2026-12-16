# Satellite source policy

Only DeltaX-MRV and DeltaX-EarthEngine acquire and retain satellite observations for the DeltaX platform. Other projects consume the existing archives, not external satellite providers. Independent non-satellite sources remain in their owning project. Preserve user-approved territory/date/source rules, original values, quality metadata and provider restrictions. Never synthesize missing source data.

Private read-only DEM service: run `uvicorn archive_api:app` in the approved private infrastructure with fastapi, uvicorn, pyproj, shapely and affine installed, and DELTAX_EE_DEM_SQL set to a recovered native DEM SQLite archive. POST /api/satellite/elevation accepts points (lat, lon) and returns values only within stored territories and valid native cells, including source lineage. It never queries external services. Configure consumer origin/authentication in private deployment; no public URL or deployment is assumed.

For WFP/UCSB CHIRPS3 RNL rainfall, the original product must remain identified as WFP/UCSB; the archive endpoint reads only the exact native file stored under DELTAX_EE_CHIRPS3_RNL_DIR. Do not substitute CHIRPS v2 or another rainfall product. GET /api/satellite/chirps3-rnl takes day, lon, lat. This adapter requires rasterio and a mounted archive. No external fallback.

Verified source artifacts from the existing recovery run 49369615283: panama-nov2026-dem_copernicus (artifact 16797143859) and panama-nov2026-s2_l2 (16796524753). Configure DELTAX_EE_DEM_SQL and DELTAX_EE_S2_SQL with those extracted SQLite files in the private runtime. The test workflow satellite-archive-verify.yml reads only these previously recovered artifacts. Run the private service with `uvicorn archive_api:app --host 127.0.0.1 --port 8765` behind the existing authorized gateway; do not publish archive data or expose the unauthenticated API. GitHub Pages cannot host this Python service. Production deployment requires an existing private server/gateway and its real URL.

## Panama native LiDAR

GEDI is excluded from active EarthEngine acquisition for every territory by instruction of 2026-12-16. Do not request, recover, retry or consolidate its products. Historical artifacts are not modified. The active native LiDAR adapter retains ICESat-2 ATL08 V7 only; availability must be verified before any further download. No new acquisition is authorized by this change. Existing Panama geometries, numerical storage, source lineage and separate optional map publication remain unchanged.
