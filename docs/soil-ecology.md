# DeltaX · Soil and Ecological Intelligence

## Sources and provenance
- OpenLandMap, EnvirometriX / OpenGeoHub, catalog assets in `engine/soil_ecology.py` (CC BY-SA 4.0). Native 250 m predictions, depth points 0, 10, 30, 60, 100 and 200 cm; not Soildb 30 m intervals. Soildb/30 m can be evaluated separately; no downsampling presented as increased precision.
- Global Soil Explorer: https://soilmap.josuekpodo.com/ — Han, Ines, Koo (2015), Harvard Dataverse, https://doi.org/10.7910/DVN/1PEEY0. Nearest gridded profile (~10 km), with distance, original JSON and provider SOL. Do not use as a measured plot profile.
- RESOLVE/ECOREGIONS/2017 (CC BY 4.0), Dinerstein et al. 2017 https://doi.org/10.1093/biosci/bix014. Ecoregion overlap based on area of intersection; not a species inventory nor current protection map.

Open the integrated viewer at `site/soil-ecology.html`. The original three interactive viewers are linked directly (not embedded or cloned); the DeltaX viewer has country selection, coordinates and interactive territory statistics, live nearest-profile query and ecoregion point lookup, JSON download and DSSAT .SOL link. It does not fabricate unavailable data.

## Operational acquisition
The workflow `Soil and ecology native acquisition` uses the existing `panama_numeric.fetch_band` and MRV master registry. On its initial push the priority scope is SV-05 plus PA-BIOMUSEO-01, PA-PNM-01 and PA-ANCON-01. Manually run scope `all` to cover the 25 SV cooperatives plus three Panama parks. PE and DO remain available for point queries; no unverified territorial polygons are invented. Existing SoilGrids sources are retained, not replaced. SQL values are raw in native grids, physical conversions applied only in the JSON output. Aggregation is unweighted among intersecting native cells; categorical bands use mode/count, not mean. OpenLandMap classes are predicted, not class probabilities. The published snapshot marks no-data and error bands. Model outputs such as infiltration coefficients or carbon stock require further validated transformations. No modifications to CFD, remote sensing acquisition or MRV engines.

Artifacts: `soil-ecology-native` (SQLite, raw/provenance/progress), `soil-ecology-site` (GeoJSON plus source metadata and summaries). Native data uses CC BY-SA 4.0; profile source cited and original response supplied. Pages republishes the latest available snapshot from main after the run completes. Any consumers should ingest this versioned contract and validate source/units rather than use arbitrary assumptions.

The acquisition workflow uses repository's established short-lived GEE authentication. The pages workflow downloads its snapshot artifact when available, without requiring secrets in the browser. No bulk global downloads. 
