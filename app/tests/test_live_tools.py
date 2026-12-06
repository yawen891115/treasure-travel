"""The scripts you run with real keys: their logic is tested here without any key or network."""

import sys
from pathlib import Path

from fake_llm import FakeLLM

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import find_place_ids  # noqa: E402
import live_check  # noqa: E402

PLACE = {"id": "ica", "name": "Institute of Contemporary Art", "lat": 42.3528, "lng": -71.0434}


def result(gid, name, lat, lng):
    return {
        "id": gid,
        "displayName": {"text": name},
        "formattedAddress": "somewhere, Boston",
        "location": {"latitude": lat, "longitude": lng},
    }


def test_closest_result_is_chosen_and_accepted():
    near = result("near", "Institute of Contemporary Art/Boston", 42.3529, -71.0435)
    far = result("far", "Institute of Contemporary Art", 42.40, -71.10)
    match = find_place_ids.best_match(PLACE, [far, near])
    assert match[0] == "near" and match[3] < 50
    assert find_place_ids.is_ok(match)


def test_far_or_differently_named_results_need_a_human_check():
    far = find_place_ids.best_match(
        PLACE, [result("far", "Institute of Contemporary Art", 42.40, -71.10)]
    )
    other = find_place_ids.best_match(PLACE, [result("x", "Joe's Pizza", 42.3528, -71.0434)])
    assert not find_place_ids.is_ok(far)
    assert not find_place_ids.is_ok(other)
    assert find_place_ids.best_match(PLACE, []) is None
    assert not find_place_ids.is_ok(None)


def test_claude_check_plans_and_validates_with_a_stand_in_model(monkeypatch):
    monkeypatch.setattr(live_check, "ClaudeLLM", FakeLLM)
    ok, detail = live_check.check_claude()
    assert "stops:" in detail and "validator:" in detail
    assert ok, detail


def test_checks_are_skipped_without_keys(monkeypatch, capsys):
    for name in ("ANTHROPIC_API_KEY", "LLM_MODEL", "GOOGLE_MAPS_API_KEY", "GOOGLE_PLACE_IDS_FILE"):
        monkeypatch.delenv(name, raising=False)
    assert live_check.main() == 0
    assert capsys.readouterr().out.count("SKIP") == 2


def test_a_failing_check_is_reported_not_hidden(monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("LLM_MODEL", "x")
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)

    def broken():
        raise RuntimeError("bad key")

    monkeypatch.setattr(live_check, "CHECKS", [("Claude", ("ANTHROPIC_API_KEY",), broken)])
    assert live_check.main() == 1
    assert "FAIL Claude: RuntimeError: bad key" in capsys.readouterr().out
