# Earth Engine quota attribution (read-only)

## Actual source of usage measurements
Use Google Cloud Monitoring, not job duration, pixel counts, or request counts.
The two official DELTA metrics are:

- `earthengine.googleapis.com/project/cpu/usage_time`: completed successful
  requests (EECU-seconds).
- `earthengine.googleapis.com/project/cpu/in_progress_usage_time`: all
  requests as processing is reported (EECU-seconds).

Do not add the two metrics; both may represent the same work. They are not
billing or a direct reading of the configured daily quota. No data does not
mean zero. Raw DELTA samples are summed (not rates); a point crossing the
left boundary is separately reported without an artificial prorating rule.
Convert EECU-seconds to EECU-hours by dividing by 3600. Group by workload
tag, computation type, and client type; only the explicit `deltax-ee-<source>-<target>`
convention created in phase 1 is interpreted as source/target. Historic
untagged requests cannot be assigned to a particular repository, product
or territory. A source-wide projection/metadata/catalog tag is not a
territory; keep it as a distinct shared operation. Tags can be supplied by
clients and are not proof of the identity of the caller.

Official documentation:
- https://developers.google.com/earth-engine/guides/monitoring_usage
- https://docs.cloud.google.com/monitoring/api/metrics_gcp_d_h#earthengine
- https://docs.cloud.google.com/monitoring/api/resources
- https://developers.google.com/earth-engine/guides/cost_controls

## Access probe and private usage report

The public GitHub workflow uses the **existing** GEE workload identity to
check Cloud Monitoring access only on trusted main or manual runs of the
workflow. It queries headers but prints only accessibility/error status,
never project identifiers, tags, series values, account names or tokens.
It also checks whether the known SQL/service settings are configured and,
for local paths, mounted. No satellite downloads, new service, data changes,
IAM changes, quota changes, or billing changes. A configured service origin
alone is not proof of connectivity. Public CI deliberately cannot generate
a detailed usage report.

From an authorized **private environment** with existing ADC credentials
and the canonical Google Cloud project ID:

```sh
python -m pip install google-auth requests
python scripts/earthengine_usage.py --project "$GEE_PROJECT_ID" --access-only
python scripts/earthengine_usage.py --project "$GEE_PROJECT_ID" \
  --start 2026-12-23T00:00:00-03:00 --end 2026-12-26T00:00:00-03:00
```

The command accepts other explicit intervals; the default is seven recent
days solely for the diagnostic. The report filters the Earth Engine project
resource by its canonical project ID, not a broader metrics scope. If an
identifier is a numerical project number and series are absent, use the
canonical project ID for the resource label. It paginates raw samples,
rejects incomplete responses and duplicated points, and distinguishes no
series from measured zero. Store detailed utilization in an authorized
private environment, not public GitHub Actions logs.

If the existing identity receives permission denied, an authorized project
administrator can review the error and grant **only read-only access**:
`monitoring.timeSeries.list` (usually `roles/monitoring.viewer` on the
correct project, or an equivalent narrow permission). If service is
disabled or a scope is missing, the administrator should assess that
specific condition. The patch does not enable APIs or change IAM.

The direct central SQL remains the existing authoritative mount/private
service. The latest known numerical archives in Actions are partial historic
recoveries and are not promoted to a central deployment. The automated
daily acquisition must wait until the actual central mount or authorized
service has been verified.
