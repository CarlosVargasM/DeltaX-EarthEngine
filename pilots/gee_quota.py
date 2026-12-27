"""Quota recognition and workload tags for independent Earth Engine checks."""
import hashlib
import re


def daily_quota_rejected(error):
    """Recognize the explicit daily EECU quota, not generic transient throttling."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if "daily_eecu_usage_time" in str(error):
            return True
        error = error.__cause__ or error.__context__
    return False


def tag_check(ee, territory, operation):
    tag = re.sub(r"[^a-z0-9_-]", "-", f"deltax-ee-s2_l2-check-{operation}-{territory}".lower()).strip("-_")
    if len(tag) >= 64:
        tag = tag[:50] + "-" + hashlib.sha256(tag.encode()).hexdigest()[:12]
    ee.data.setWorkloadTag(tag)
    return tag
