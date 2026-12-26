"""Test Cloud Monitoring accounting/privacy without networks or credentials."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import earthengine_usage as usage

START = datetime(2026, 12, 24, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, tzinfo=timezone.utc)
PROJECT = "deltax-test"
METRIC = usage.METRICS["completed"]


def pt(start, end, value):
    return {"interval": {"startTime": start, "endTime": end}, "value": {"doubleValue": value}}


def series(tag, points):
    return {"metric": {"type": METRIC, "labels": {"workload_tag": tag, "compute_type": "online"}},
            "resource": {"type": usage.RESOURCE, "labels": {"resource_container": PROJECT, "location": "global"}},
            "metricKind": "DELTA", "valueType": "DOUBLE", "unit": "s{CPU}", "points": points}


class Response:
    def __init__(self, value, code=200):
        self.value = value
        self.status_code = code
        self.ok = code == 200

    def json(self):
        return self.value


class Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.responses)


class UsageTests(unittest.TestCase):
    def test_two_pages_raw_delta_and_boundary(self):
        page_one = {"timeSeries": [series("deltax-ee-s2_l2-PA-ANCON-01", [
            pt("2026-12-24T01:00:00Z", "2026-12-24T01:00:10Z", 3600),
            pt("2026-12-23T23:59:55Z", "2026-12-24T00:00:05Z", 90)])],
                    "nextPageToken": "next"}
        page_two = {"timeSeries": [series("", [
            pt("2026-12-24T02:00:00Z", "2026-12-24T02:00:10Z", 1800)])]}
        s = Session([Response(page_one), Response(page_two)])
        r = usage.report(s, PROJECT, METRIC, START, END)
        self.assertEqual(r["observed_eecu_seconds"], 5400)
        self.assertEqual(r["boundary_overlap_eecu_seconds"], 90)
        self.assertEqual(r["groups"][1]["source"], "s2_l2")
        self.assertEqual(r["groups"][1]["target"], "PA-ANCON-01")
        self.assertEqual(r["groups"][1]["eecu_hours"], 1)
        self.assertEqual(r["groups"][0]["attribution"], "untagged")
        self.assertEqual(s.calls[1][1]["params"]["pageToken"], "next")
        self.assertNotIn("aggregation", s.calls[0][1]["params"])

    def test_unavailable_not_zero_and_safe_errors(self):
        s = Session([Response({"error": {"status": "PERMISSION_DENIED",
                                         "message": "secret subject and project"}}, 403),
                     Response({})])
        r = usage.check_access(s, PROJECT, START, END)
        self.assertEqual(r["completed"], {"state": "unavailable", "http_status": 403, "reason": "PERMISSION_DENIED"})
        self.assertEqual(r["in_progress"]["state"], "accessible_no_series_not_zero")
        self.assertNotIn("secret", str(r))
        self.assertEqual(s.calls[0][1]["params"]["view"], "HEADERS")

    def test_empty_report_is_not_zero(self):
        r = usage.report(Session([Response({})]), PROJECT, METRIC, START, END)
        self.assertIsNone(r["observed_eecu_seconds"])
        self.assertEqual(r["status"], "no_data_not_zero")

    def test_partial_response_not_reported_as_complete(self):
        s = Session([Response({"executionErrors": [{"code": 3}]})])
        with self.assertRaisesRegex(usage.QueryError, "PARTIAL_RESPONSE"):
            usage.report(s, PROJECT, METRIC, START, END)

    def test_duplicate_point_is_rejected(self):
        point = pt("2026-12-24T01:00:00Z", "2026-12-24T01:00:10Z", 1)
        s = Session([Response({"timeSeries": [series("", [point, point])]})])
        with self.assertRaisesRegex(usage.QueryError, "DUPLICATE_DELTA_POINT"):
            usage.report(s, PROJECT, METRIC, START, END)

    def test_filter_uses_exact_project_and_metric(self):
        f = usage.usage_filter(PROJECT, METRIC)
        self.assertIn('resource.labels.resource_container = "deltax-test"', f)
        self.assertIn(METRIC, f)
        with self.assertRaises(ValueError):
            usage.usage_filter('bad" OR project="other', METRIC)


if __name__ == "__main__":
    unittest.main()
