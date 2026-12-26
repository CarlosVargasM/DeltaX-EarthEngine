# Existing native SQL preflight for incremental EarthEngine extraction

The shared authority remains the existing EarthEngine SQL; no new permanent
archive, satellite source, geometry, or schema is introduced.

## Direct inspection (no provider access)
Run on the authorized runtime where the central partition is already mounted:

```sh
python pilots/central_sql_inventory.py --archive /actual/mounted/PA-s2_l2.sqlite --source s2_l2
python pilots/territorial_date_download.py --country PA --source s2_l2 \
  --master-dir /actual/master/engine --output /actual/mounted/PA-s2_l2.sqlite --inventory-only
```

Replace the example paths with the **existing** authorized mount and master.
The second command also verifies geometries against the master. Reports
describe stored acquisitions and counts (including valid values and band
statuses), not full coverage. The acquisition date range is not evidence
that all dates or provider scenes were ingested. The archive is opened
read-only; missing/invalid SQL, source/geometry mismatch, incorrect primary
keys, or inconsistent completed bands stop acquisition before Earth Engine
authentication. A failed band is not promoted to completed. Zero-cell done
bands remain valid. The download adapter requires the SQL to exist; use
`--initialize-empty` only for explicit first acquisition of a genuinely
new archive, not for resuming an archive.

The existing GitHub legacy recovery workflow still recovers unexpired
artifacts from its existing history (by exact most recent artifact ID,
not ambiguous run/name). Neither a recovered artifact nor this validation
is proof that the entire central archive is accessible. Missing artifacts
now fail rather than silently initialize a new SQL. Validated SQL can
be preserved after a provider failure; unvalidated recovery is not
republished by the numerical workflow. LiDAR recovery also uses the exact
artifact ID and fails when no existing archive can be restored; its native
ingestion schema is unchanged.

The actual direct central service origin or mounted filesystem is not
verified by the GitHub-hosted runner. Do not configure the daily central
task to substitute partial artifacts for the authoritative SQL. An
authorized deployment must provide the actual existing mount (or the
approved direct service). Connecting or publishing that deployment is
outside this patch.

## Verification on 2026-12-26

- Artifact 17770530718, existing PA Sentinel-2 L2 numerical recovery from
  run 51590390643: SQLite file 225,554,432 bytes, integrity valid, 2 stored
  acquisitions, 112 completed territory/asset/band records, 596,795 stored
  observations including 596,788 valid; all three stored Panama geometries
  match the current MRV master. File SHA-256 unchanged by read-only inventory.
- This validation contacted GitHub, not Earth Engine; it used no provider
  quota and did not duplicate or modify the authoritative archive.
- Offline regressions verify absent SQL does not create files or contact a
  provider; invalid SQL and geometry mismatch are rejected; data and status
  counts match; results from the previous exact-grid extraction regression
  are preserved.
