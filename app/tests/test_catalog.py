"""The place catalog: every entry is complete, and what was checked says where it was checked."""

import json
import re

from agent.constraints import DAYS, is_open
from agent.index import DEFAULT_CATALOG, Catalog, weekly_hours

ALL = json.loads(DEFAULT_CATALOG.read_text())["places"]
PLACES = [p for p in ALL if "overture_id" not in p]  # the hand-checked ones
HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def test_every_place_has_the_fields_the_planner_needs():
    assert len(PLACES) == 38
    assert len({p["id"] for p in ALL}) == len(ALL)
    for p in ALL:
        assert HHMM.fullmatch(p["open"]) and HHMM.fullmatch(p["close"]) and p["open"] < p["close"]
        assert p["visit_minutes"] > 0 and p["cost_per_person"] >= 0
        assert 42.2 < p["lat"] < 42.5 and -71.2 < p["lng"] < -70.9


def test_day_exceptions_use_real_days_and_valid_times():
    for p in PLACES:
        for day, text in p.get("hours_by_day", {}).items():
            assert day in {d[:3] for d in DAYS}, (p["id"], day)
            assert text == "closed" or re.fullmatch(r"\d\d:\d\d-\d\d:\d\d", text), (p["id"], text)


def test_verified_means_a_source_and_a_check_date():
    for p in ALL:
        assert set(p["verified"]) <= {"hours", "price"}
        if p["verified"]:
            assert p["source"].startswith("https://") and re.fullmatch(
                r"\d{4}-\d\d-\d\d", p["checked"]
            )


def test_closed_days_are_closed_in_the_planner():
    index = Catalog()
    gardner = index.hours[index.by_id["gardner"]]
    tuesday, thursday = DAYS.index("tuesday"), DAYS.index("thursday")
    assert is_open(gardner, tuesday, 12 * 60, 13 * 60) is False
    assert is_open(gardner, thursday, 20 * 60, 20 * 60 + 30) is True  # late opening
    assert (
        is_open(gardner, DAYS.index("saturday"), 10 * 60, 11 * 60) is True
    )  # opens at 10 on weekends


def test_weekly_hours_default_to_the_usual_window():
    week = weekly_hours({"open": "09:00", "close": "17:00"})
    assert [text for _, text in week] == ["09:00-17:00"] * 7


def test_hand_checked_sights_outrank_imported_places_for_a_short_query():
    top = [r["name"] for r in Catalog().search("history walk", k=6)]
    imported = {p["name"] for p in ALL if "overture_id" in p}
    assert sum(name not in imported for name in top) >= 4
