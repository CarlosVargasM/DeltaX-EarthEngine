"""Read Cloud Monitoring DELTA EECU-seconds; never call the Earth Engine API."""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
import os
import re
from urllib.parse import quote

METRICS = {
    "completed": "earthengine.googleapis.com/project/cpu/usage_time",
    "in_progress": "earthengine.googleapis.com/project/cpu/in_progress_usage_time",
}
SCOPES = ["https://www.googleapis.com/auth/monitoring.read"]
RESOURCE = "earthengine.googleapis.com/Project"
UTC = timezone.utc


def timestamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include offset")
    return dt.astimezone(UTC)


def rfc3339(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def usage_filter(project, metric):
    if not re.fullmatch(r"[a-z][a-z0-9-]*|[0-9]+", project):
        raise ValueError("Use the existing Google Cloud project identifier")
    if metric not in METRICS.values():
        raise ValueError("Unsupported EECU metric")
    return (f'metric.type = "{metric}" AND resource.type = "{RESOURCE}" '
            f'AND resource.labels.resource_container = "{project}"')


class QueryError(RuntimeError):
    def __init__(self, http_status, reason):
        self.http_status = http_status
        self.reason = reason
        super().__init__(f"Monitoring HTTP {http_status}: {reason}")


def page(session, project, metric, start, end, headers_only=False, token=None):
    query = {
        "filter": usage_filter(project, metric),
        "interval.startTime": rfc3339(start),
        "interval.endTime": rfc3339(end),
        "view": "HEADERS" if headers_only else "FULL",
        "pageSize": 1000,
    }
    if token:
        query["pageToken"] = token
    response = session.get("https://monitoring.googleapis.com/v3/projects/"
                           + quote(project, safe="") + "/timeSeries", params=query, timeout=60)
    if not response.ok:
        # Never publish server messages, bearer credentials, project data or IAM subjects.
        reason = "UNKNOWN"
        try:
            payload = response.json().get("error", {})
            status = payload.get("status", "")
            if re.fullmatch(r"[A-Z_]+", status):
                reason = status
            for detail in payload.get("details", []):
                value = detail.get("reason", "")
                if re.fullmatch(r"[A-Z_]+", value):
                    reason = value
                    break
        except (ValueError, AttributeError, TypeError):
            pass
        raise QueryError(response.status_code, reason)
    payload = response.json()
    if payload.get("executionErrors") or payload.get("unreachable"):
        raise QueryError(200, "PARTIAL_RESPONSE")
    return payload


def classify_tag(tag):
    """Infer source and target only for the explicit DeltaX tag convention."""
    if not tag:
        return "untagged", None, None
    if not tag.startswith("deltax-ee-"):
        return "other_tag", None, None
    source, sep, target = tag[len("deltax-ee-"):].partition("-")
    if not (source and sep and target):
        return "unrecognized_deltax_tag", None, None
    return "deltax_ee_tag", source, target


def report(session, project, metric, start, end):
    """Sum raw DELTA values, without rate conversion or joining the two metrics.

    Points selected by the API can overlap the left boundary. Such values are
    reported separately rather than prorated or silently counted as exact.
    """
    groups = defaultdict(lambda: {"eecu_seconds": 0.0, "points": 0,
                                  "start_boundary_eecu_seconds": 0.0, "start_boundary_points": 0})
    seen = set()
    series_count = 0
    token = None
    tokens = set()
    while True:
        payload = page(session, project, metric, start, end, token=token)
        for series in payload.get("timeSeries", []):
            if series.get("metricKind") != "DELTA" or series.get("valueType") != "DOUBLE":
                raise QueryError(200, "UNEXPECTED_METRIC_KIND")
            if series.get("unit") not in (None, "s{CPU}"):
                raise QueryError(200, "UNEXPECTED_UNIT")
            res = series.get("resource", {})
            if res.get("labels", {}).get("resource_container") != project:
                raise QueryError(200, "UNEXPECTED_RESOURCE")
            series_count += 1
            labels = series.get("metric", {}).get("labels", {})
            key = (labels.get("workload_tag") or "", labels.get("compute_type") or "unknown",
                   labels.get("client_type") or "unknown")
            identity = json.dumps([series.get("metric"), res], sort_keys=True)
            for point in series.get("points", []):
                interval = point.get("interval", {})
                a, b = timestamp(interval["startTime"]), timestamp(interval["endTime"])
                unique = (identity, a, b)
                value = float(point["value"]["doubleValue"])
                if unique in seen:
                    raise QueryError(200, "DUPLICATE_DELTA_POINT")
                seen.add(unique)
                if not a < b or not start < b <= end or not math.isfinite(value) or value < 0:
                    raise QueryError(200, "INVALID_DELTA_POINT")
                g = groups[key]
                if a < start:
                    g["start_boundary_eecu_seconds"] += value
                    g["start_boundary_points"] += 1
                else:
                    g["eecu_seconds"] += value
                    g["points"] += 1
        token = payload.get("nextPageToken")
        if not token:
            break
        if token in tokens:
            raise QueryError(200, "REPEATED_PAGE_TOKEN")
        tokens.add(token)
    rows = []
    for (tag, compute, client), value in sorted(groups.items()):
        category, source, target = classify_tag(tag)
        rows.append({"workload_tag": tag or None, "compute_type": compute, "client_type": client,
                     "attribution": category, "source": source, "target": target, **value,
                     "eecu_hours": value["eecu_seconds"] / 3600})
    return {"metric": metric, "start_utc": rfc3339(start), "end_utc": rfc3339(end),
            "status": "observed" if rows else "no_data_not_zero", "series_pages_count": series_count,
            "observed_eecu_seconds": sum(x["eecu_seconds"] for x in rows) if rows else None,
            "boundary_overlap_eecu_seconds": sum(x["start_boundary_eecu_seconds"] for x in rows) if rows else None,
            "groups": rows}


def check_access(session, project, start, end):
    """Public-CI-safe output: only permission/availability status, never usage values."""
    results = {}
    for name, metric in METRICS.items():
        try:
            result = page(session, project, metric, start, end, headers_only=True)
            results[name] = {"state": "accessible_with_series" if result.get("timeSeries")
                             else "accessible_no_series_not_zero"}
        except QueryError as exc:
            results[name] = {"state": "unavailable", "http_status": exc.http_status, "reason": exc.reason}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=os.environ.get("GEE_PROJECT_ID"))
    parser.add_argument("--start", help="RFC3339 inclusive start boundary; otherwise recent 7 days")
    parser.add_argument("--end", help="RFC3339 end boundary; otherwise current UTC")
    parser.add_argument("--access-only", action="store_true", help="Status only, safe for public CI")
    args = parser.parse_args()
    end = timestamp(args.end) if args.end else datetime.now(UTC)
    start = timestamp(args.start) if args.start else end - timedelta(days=7)
    if not args.project or start >= end:
        parser.error("A configured existing project and valid interval are required")
    if os.environ.get("GITHUB_ACTIONS") == "true" and not args.access_only:
        parser.error("Full usage reports must run privately, not in public CI")
    try:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        credentials, _ = google.auth.default(scopes=SCOPES)
        session = AuthorizedSession(credentials)
        if args.access_only:
            print(json.dumps(check_access(session, args.project, start, end), sort_keys=True))
        else:
            print(json.dumps({name: report(session, args.project, metric, start, end)
                              for name, metric in METRICS.items()}, indent=2, sort_keys=True))
    except QueryError as exc:
        parser.exit(1, str(exc) + "\n")
    except Exception as exc:
        # The exception type is useful for diagnosis, unlike raw credential messages.
        parser.exit(1, "Monitoring request unavailable: " + type(exc).__name__ + "\n")


if __name__ == "__main__":
    main()
