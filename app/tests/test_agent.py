"""Agent loop with the fake model, over the curated Boston catalog."""

import pytest


@pytest.fixture(scope="module")
def index():
    from agent.index import Catalog

    return Catalog()


def test_agent_with_tools_checks_hours_and_submits(index):
    from agent.agent import TripAgent
    from agent.llm import FakeLLM
    from agent.maps import OfflineMaps

    agent = TripAgent(FakeLLM(), index, OfflineMaps(index), use_tools=True)
    out = agent.run("Two of us on Saturday from 10:00, art museums and coffee, 3 stops")
    assert out["itinerary"] and len(out["itinerary"]["stops"]) >= 1
    assert "get_opening_hours" in out["tool_calls"] and out["tool_calls"][-1] == "submit_itinerary"


def test_tools_return_errors_instead_of_crashing(index):
    from agent.maps import OfflineMaps
    from agent.tools import ToolBox

    box = ToolBox(index, OfflineMaps(index))
    assert "error" in box.run("get_opening_hours", {"place_id": "does-not-exist", "day": "Monday"})
    assert "error" in box.run(
        "submit_itinerary", {"stops": [{"place_id": "x", "arrive": "10", "leave": "11"}]}
    )


def test_agent_stops_when_a_plan_takes_too_long(index):
    from agent.agent import TIMEOUT_REPLY, TripAgent
    from agent.llm import FakeLLM
    from agent.maps import OfflineMaps

    agent = TripAgent(FakeLLM(), index, OfflineMaps(index), use_tools=True, max_seconds=-1)
    out = agent.run("Two of us on Saturday from 10:00, art museums and coffee, 3 stops")
    assert out["itinerary"] is None and out["reply"] == TIMEOUT_REPLY
    assert out["steps"] == 1  # one model call was made; no further ones were paid for
