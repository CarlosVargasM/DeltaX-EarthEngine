import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilots"))
from gee_territory_check import compare, default_months, merge


def test_default_months_compare_the_same_season():
    assert default_months(date(2026, 12, 26)) == ["2025-11", "2026-11"]
    assert default_months(date(2027, 1, 3)) == ["2025-12", "2026-12"]


def test_reports_are_joined_and_other_files_ignored(tmp_path):
    row = {"cluster": "a", "month": "2026-11", "status": "calculated", "area_valid_ha": 2.0, "biomass_t": 30.0}
    published = {"months": [{"month": "2026-11", "biomass_t_ha": 10.0}]}
    report = {"territory": "T-1", "geometry_sha256": "x", "clusters": [row], "comparison": compare([row], published)}
    (tmp_path / "T-1").mkdir()
    (tmp_path / "T-1/T-1.json").write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "forest.json").write_text("{}", encoding="utf-8")
    result = merge(tmp_path, tmp_path / "out.txt")
    assert result["territories"]["T-1"]["comparison"][0]["difference_pct"] == 50
    assert json.loads((tmp_path / "out.txt").read_text(encoding="utf-8")) == result


def test_nothing_is_published_without_comparisons(tmp_path):
    with pytest.raises(SystemExit):
        merge(tmp_path, tmp_path / "out.txt")
