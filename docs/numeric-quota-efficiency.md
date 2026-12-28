# Numerical archive quota efficiency — phase 1

Scope: the shared numerical extraction engine used by the territorial date adapter.
The 24 December 2026 GitHub Actions run 51590390643 had 22 quota-failed
jobs of the 30 first-page jobs reviewed. Sentinel-2 Level 2A in Panama logged
260,651 newly completed numeric values from one scene (47 territory-band
combinations), then hit the custom daily EECU quota. This is an observation
count, not a measured EECU count.

## Changes

- Group only pending bands with the exact same CRS and native affine transform.
- Reuse a band's original Earth Engine projection lookup across territories.
- Use one independent value and mask for every band; never change resolution,
  resample, aggregate, drop a band, or replace the native grid key.
- Eliminate rectangular tiles only when no native cell intersects the official
  geometry. Keep the original cell-boundary intersection predicate.
- Preserve existing successful SQL keys and commit each completed group
  atomically. On a quota rejection rollback the pending group and stop without
  retrying. On a non-quota Earth Engine group rejection, retry as individual
  bands to preserve acquisition completeness.
- Attribute catalog, projection, metadata and acquisition operations with Earth
  Engine workload tags prefixed with deltax-ee; print successful computePixels
  request counts and skipped empty tiles for each completed group.

## Verification

Offline regression uses deterministic mocked Earth Engine responses, real
SQLite, NumPy, Affine, Shapely and pyproj. It checks independent native cell
values, masks, SQL grid keys and dtypes, two resolutions, restart without
re-requesting completed bands, failure rollback with no quota retry,
fallback to an individual band, and projection reuse across territories.
The four-band synthetic example compares 11 legacy pixel calls with four
grouped calls (63.6% fewer requests) while retaining all selected values.
This is **not** a measured EECU reduction. Online acceptance must compare
identical small scopes with Cloud Monitoring (Used EECUs grouped by workload
tag) when an authorized quota is available.

## Daily quota in the territorial download

- Sources run one at a time, in the order of the workflow matrix, and Panama
  before El Salvador. Change the order there to change the priority.
- When the quota ends the extractor exits with 75: the job keeps what it stored
  and ends with a warning, and the remaining sources are not requested in that
  run. Any other failure still ends in error, also when the quota ended later.
- A green run can therefore be incomplete: its warnings and notices say what is
  pending. To continue another day start a new run; "Re-run failed jobs" does
  not repeat sources that only lacked quota.
- Before the read-only preflight, `pilots/merge_preserved_archive.py` adds the
  complete bands preserved in `data/native-archives` that the last artifact
  lacks. It never changes a band already done.

## Remaining work

- Connect the daily workflow to the verified central SQL inventory before
  acquisition; fail explicitly when an expected existing archive cannot be
  restored. Do not silently replace the database with a new one.
- Evaluate reliable per-scene footprints and source availability to avoid
  non-overlapping or redundant catalog queries, without losing expected masks
  or valid data.
- Attribute usage across the other repositories sharing the Google Cloud
  project, using Cloud Monitoring. No quota limits, cloud billing settings,
  stored SQL, geometries, or upstream source catalogs are changed here.

- The acquisition also stops by itself, with 76, 4 h 45 min after the start of the job or with less than 4 GB of free disk,
  always between two complete groups of bands. The SQL is checked and saved, the job ends with a
  warning, the next sources continue and a later run resumes the rest. When the disk is the limit, a
  later run restores the same SQL and hardly advances: the partition must then be stored in less space.

## Territories outside the image and daily use of the quota (2026-12-27)

- `filterBounds` selects the images of a whole country, so every territory was requested in every image.
  In the six Sentinel-2 tiles over El Salvador, 2,000 of 3,309 windows per group of bands (60.4 %)
  belonged to territories outside the tile. The effect on EECU is not measured: empty windows may cost less.
- A territory is now skipped only when its native window does not touch the extent that Earth Engine
  declares for the band (`dimensions`, `origin`, `crs_transform`). Without that proof it is requested as before.
  It is recorded as `done` with `expected=0` and `valid=0`; there is no native cell to store.
- Check with the preserved archives: 283 stored territory-bands, 34 outside the image, none of them
  with a valid value, and 21,520 stored rows that were all empty. The stored rows are not changed.
- Images are requested by identifier, so no request repeats the search in the catalogue.
- The download runs every day at 11:00 UTC, because the quota is renewed every day; the 27th is left for
  the monthly check. The soil acquisition starts when that check ends.
- First run with the provider (52125018304): images by identifier and territories outside the image work.
  It also showed two failures that the offline tests hid. Earth Engine rejects workload tags with
  capitals, so no pixel request was sent since 2026-12-26 19:01 (Chile), nor by the monthly check. And
  the MODIS grid, SR-ORG:6974, is unknown to PROJ and was sent as a definition instead of as a code.
- The tags are now lowercase and a test uses the validation of the library. The MODIS request with its
  code is still to be confirmed with the provider.

## Territories in one request

- In coarse grids a territory is a few pixels. The run of 2026-12-27 sent 30,150 pixel requests for GPM in
  El Salvador (1,199 images, 25 territories, 112 minutes) and 12,225 for ERA5-Land (489 images, 115 minutes).
- When the territories pending the same bands fit in one window of 128 x 128 native pixels, one request reads
  them all. Each territory keeps only the cells that it touches, so the SQL is the same. If the request fails,
  each territory is requested alone; with the daily quota nothing is repeated.
- The projection is asked once for each different grid of an image, not for every band, and is reused only when
  the answer is the one of the image metadata. ERA5-Land has 69 bands.
- Verified offline with the 28 territories of the master and the grids of GPM, ERA5-Land, SMAP, OISST and
  Sentinel-5P: identical SQL dumps, 25 requests to 1 in El Salvador. Sentinel-5P does not fit in one window
  there and keeps its separate requests. Time and EECU with the provider are still to be measured.

## Only the bands in use

- The audit of 2026-12-28 found that no page, model or program of DeltaX uses 278 of the 330 bands of the daily
  download. They took 2.8 of the 3.9 GB stored in December and 77 % of the processing time.
- `BANDS` in `pilots/territorial_date_download.py` lists what is requested: 41 bands of 8 sources. A band or a source is
  asked for again by adding it there and in the matrix of the workflow. `--all-bands` asks for a whole product.
- Sentinel-2 is stored once, by DeltaX-MRV. Its index of December has the 58 L2A scenes that this download had, with the
  same ten bands and the classification. The L1C copy is not requested either.
- What was already downloaded is not deleted, but the artifacts of the removed sources are not renewed: they expire
  90 days after their last run, at the end of March 2027.
- LiDAR (ATL08, ATL03 and GEDI) is searched only by hand: the daily searches of December found no acquisition. NASA
  publishes these data weeks or months after the pass, so a later search is still needed to have December.
