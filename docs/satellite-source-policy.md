# Satellite source policy

Only DeltaX-MRV and DeltaX-EarthEngine acquire and retain satellite observations for the DeltaX platform. Other projects consume the existing archives, not external satellite providers. Independent non-satellite sources remain in their owning project. Preserve user-approved territory/date/source rules, original values, quality metadata and provider restrictions. Never synthesize missing source data.

Private read-only DEM service: run `uvicorn archive_api:app` in the approved private infrastructure with fastapi, uvicorn, pyproj, shapely and affine installed, and DELTAX_EE_DEM_SQL set to a recovered native DEM SQLite archive. POST /api/satellite/elevation accepts points (lat, lon) and returns values only within stored territories and valid native cells, including source lineage. It never queries external services. Configure consumer origin/authentication in private deployment; no public URL or deployment is assumed.

For WFP/UCSB CHIRPS3 RNL rainfall, the original product must remain identified as WFP/UCSB; the archive endpoint reads only the exact native file stored under DELTAX_EE_CHIRPS3_RNL_DIR. Do not substitute CHIRPS v2 or another rainfall product. GET /api/satellite/chirps3-rnl takes day, lon, lat. This adapter requires rasterio and a mounted archive. No external fallback.
