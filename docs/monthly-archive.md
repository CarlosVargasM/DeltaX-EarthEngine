# One archive for each month

The copies of the daily download expire after 90 days, and each partition (country and source) grew in one
SQL file from 2026-12-01. A stored value takes about 378 bytes: Sentinel-2 L2A of El Salvador, 79.5 million
observations on 2026-12-27, is about 30 GB when it is opened, and its integrity check took 10 minutes.

## Download

- Every month has its own files. December 2026 keeps the names `territorial-dec01-18-COUNTRY-SOURCE`; the
  next ones are `territorial-YYYY-MM-COUNTRY-SOURCE`. The SQL schema does not change.
- A run downloads the previous month first and then the current one. The previous month stays open until the
  26th, because some products arrive weeks later. Those that arrive after it can be requested with `month`.
- A new file is created only when the month never had a copy of the partition. If the copies expired, the job
  fails: the month is recovered from its release.
- The time limit of a job counts from its start, including the restoration and the checks.

## Permanent copy

- `monthly-archive.yml` runs on the 28th. For each of the 58 partitions it verifies the SQL and the geometry
  against the master, compresses it with xz, checks that the copy returns the same bytes and uploads it.
- The release is a **draft**: it does not expire and only the editors of the repository see it. It is complete
  when it has `manifest.json`. A complete release is never written again; saving the month again makes `-r2`.
- `docs/satellite-source-policy.md` asks not to publish archive data. Making a month public is a decision of
  the owner: run the workflow with `publish`. Do not use the button of the release page: its tag would
  start workflows that listen to pushes.
- The current month can also be saved before it ends, with `month`; the manifest says that it is still open.

## Recover a file

```sh
gh release download data-2026-12 --repo CarlosVargasM/DeltaX-EarthEngine --pattern 'SV-s2_l2.sqlite.xz'
xz -dk SV-s2_l2.sqlite.xz
```

## Verified

- Offline, with the preserved PA Sentinel-2 L2A copy and the polygons of the master: 480,210,944 bytes to
  13,729,020, the same SHA-256 after decompressing, 1,268,767 observations.
- Not yet run in GitHub: the drafts, the upload and the disk needed by the largest partition.
