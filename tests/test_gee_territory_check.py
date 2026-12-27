import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilots"))
from gee_territory_check import compare, default_months, merge, missing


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


def published(path, **territories):
    path.write_text(json.dumps({"territories": {t.replace("_", "-"): {"geometry_sha256": sha, "comparison": [{"month": m} for m in months]}
                                                for t, (sha, months) in territories.items()}}))
    return path


def test_only_territories_without_a_current_comparison_are_repeated(tmp_path):
    now, old = ["2025-11", "2026-11"], ["2025-10", "2026-10"]
    file = published(tmp_path / "p.json", SV_01=("a", now), SV_02=("old", now), SV_03=("c", old), SV_04=("d", now[:1]))
    master = {f"SV-0{i}": {"geometry_sha256": s} for i, s in enumerate("abcde", 1)}
    assert missing(file, master, now) == ["SV-02", "SV-03", "SV-04", "SV-05"]
    assert missing(tmp_path / "none.json", master, now) == sorted(master)


def test_repeating_one_territory_preserves_the_others_of_the_same_months(tmp_path):
    now = ["2025-11", "2026-11"]
    file = published(tmp_path / "p.json", SV_01=("a", now), SV_02=("b", now), SV_03=("c", ["2025-10", "2026-10"]))
    folder = tmp_path / "reports"
    folder.mkdir()
    (folder / "SV-02.json").write_text(json.dumps({"territory": "SV-02", "geometry_sha256": "new", "clusters": [{"cluster": 1}],
                                                   "comparison": [{"month": m} for m in now]}))
    result = merge(folder, file, file)["territories"]
    assert list(result) == ["SV-01", "SV-02"] and result["SV-02"]["geometry_sha256"] == "new"
