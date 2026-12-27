# Shared spectral definitions (EarthEngine / MRV)

The 34-index catalog in `pilots/spectral_catalog.json` and the provider-neutral scalar evaluator in `pilots/spectral_catalog.py` are identical to the versioned MRV definitions. Source of the shared registry: [DeltaX-MRV](https://github.com/CarlosVargasM/DeltaX-MRV/blob/main/engine/spectral_catalog.json). They are synchronized code/metadata, not duplicated satellite observations.

- Existing EarthEngine downloads and native SQL remain unchanged. This repository already archives native values per acquisition/band/grid and mask.
- Compute on archived **physical reflectance**, not raw unscaled integer DN. Match exact product/version, timestamp, geometry, CRS and affine grid; align finer bands to the prescribed 10/20 m grid with a declared resampling method. Preserve original source/masks. Never infer missing scale or offset.
- The scalar evaluator can run without Earth Engine or a network call; it is a formula check, not a full SQL-to-index processor. Native archive reconciliation and bulk derivation remain pending actual SQL access.
- Additional formulas are explicit candidates. No historical rerun has been launched and no quota is consumed by these tests.
- Aliases reuse formulas; NDBI is mathematically the sign inverse of NDMI when using the same mask and samples. Snow/water masks differ from vegetation masks.

Run: `python -m unittest discover -s tests -p test_shared_spectral_catalog.py -v`.
