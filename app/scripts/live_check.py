"""Check with your real keys that the live parts of the site work. One PASS/FAIL line per check.

  python app/scripts/live_check.py           # runs the checks whose keys are set

Claude    ANTHROPIC_API_KEY, LLM_MODEL: plans a day trip with the real model, then runs our
          own validator on the plan (a few cents; PRICE_IN_PER_MTOK and PRICE_OUT_PER_MTOK
          add a cost line).
Google    GOOGLE_MAPS_API_KEY, GOOGLE_PLACE_IDS_FILE: live opening hours and a walking route.
"""

import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.agent import TripAgent  # noqa: E402
from agent.index import Catalog  # noqa: E402
from agent.llm import ClaudeLLM  # noqa: E402
from agent.maps import GoogleMaps, OfflineMaps  # noqa: E402
from agent.validator import validate  # noqa: E402

TRIP = "Two of us, Saturday 10:00-18:00, art and coffee, 3 stops, $120 budget, walking."


def check_claude():
    index = Catalog()
    request = {
        "group_size": 2,
        "day": "saturday",
        "weekday": 5,
        "start": "10:00",
        "end": "18:00",
        "budget": 120,
        "mode": "walk",
        "max_leg_minutes": 20,
        "origin": index.origins[0],
    }
    maps = OfflineMaps(index)
    out = TripAgent(ClaudeLLM(), index, maps).run(TRIP, request=dict(request))
    problems = validate(out["itinerary"], request, index, maps)
    usage = out["usage"]
    line = (
        f"{len(out['tool_calls'])} tool calls, "
        f"{usage['input_tokens']} in / {usage['output_tokens']} out tokens"
    )
    price_in, price_out = os.environ.get("PRICE_IN_PER_MTOK"), os.environ.get("PRICE_OUT_PER_MTOK")
    if price_in and price_out:
        cost = usage["input_tokens"] * float(price_in) + usage["output_tokens"] * float(price_out)
        line += f", about ${cost / 1e6:.4f}"
    stops = [s["name"] for s in (out["itinerary"] or {}).get("stops", [])]
    return not problems and bool(stops), f"{line}; stops: {stops}; validator: {problems or 'ok'}"


def check_google():
    index = Catalog()
    today = datetime.now(ZoneInfo("America/New_York")).date()
    maps = GoogleMaps(index, trip_date=today.isoformat())
    mapped = [pid for pid in maps.place_ids if pid in index.by_id][:3]
    if not mapped:
        return False, "GOOGLE_PLACE_IDS_FILE has no place that is in the catalog"
    hours = {pid: maps.opening_hours(pid, today.weekday()) for pid in mapped}
    a, b = (tuple(index.places.iloc[index.by_id[p]][["lat", "lng"]]) for p in mapped[:2])
    minutes = maps.travel_minutes(a, b, "walk")
    return True, f"hours {hours}; walking {mapped[0]} -> {mapped[1]}: {minutes} min"


CHECKS = [
    ("Claude", ("ANTHROPIC_API_KEY", "LLM_MODEL"), check_claude),
    ("Google", ("GOOGLE_MAPS_API_KEY", "GOOGLE_PLACE_IDS_FILE"), check_google),
]


def main():
    failed = False
    for name, needs, run in CHECKS:
        missing = [k for k in needs if not os.environ.get(k)]
        if missing:
            print(f"SKIP {name}: set {', '.join(missing)}")
            continue
        try:
            ok, detail = run()
        except Exception as exc:  # report, never hide, what went wrong
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        failed |= not ok
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
