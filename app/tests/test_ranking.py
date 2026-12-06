"""The ALS taste model: scoring, search, what the website passes it, and the training export."""

import csv
import io
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
from django.core.management import call_command
from django.test import override_settings

from agent.index import Catalog
from agent.ranking import AlsRanker
from planner import views
from planner.models import PlaceFeedback

# Two taste clusters: a1, a2 point one way, b1, b2 the other.
IDS = ["a1", "a2", "b1", "b2"]
FACTORS = [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0], [0.1, 0.9]]


def test_liked_place_raises_its_neighbours_and_lowers_the_other_cluster():
    scores = AlsRanker(IDS, FACTORS).scores(liked=["a1"])
    assert scores[1] > scores[2] and scores[1] > scores[3]


def test_disliking_reverses_the_effect():
    scores = AlsRanker(IDS, FACTORS).scores(disliked=["a1"])
    assert scores[1] < scores[2]


def test_no_known_rating_means_no_scores():
    ranker = AlsRanker(IDS, FACTORS)
    assert ranker.scores() is None
    assert ranker.scores(liked=["not-in-model"]) is None
    assert not ranker.scores_for(["a1", "b1"]).any()


def test_places_missing_from_the_model_score_zero():
    scores = AlsRanker(IDS, FACTORS).scores_for(["a2", "unknown"], liked=["a1"])
    assert scores[0] != 0 and scores[1] == 0


def test_save_and_load_round_trip(tmp_path):
    AlsRanker(IDS, FACTORS).save(tmp_path / "model.npz")
    loaded = AlsRanker.load(tmp_path / "model.npz")
    assert np.allclose(loaded.scores(liked=["a1"]), AlsRanker(IDS, FACTORS).scores(liked=["a1"]))
    assert AlsRanker.load(tmp_path / "missing.npz") is None


@pytest.fixture
def catalog_with_taste_model():
    index = Catalog()
    ids = index.places["gmap_id"].tolist()
    art = [i for i, tags in zip(ids, index.places["categories"]) if "art" in tags]
    other = [i for i in ids if i not in art]
    factors = [[1.0, 0.0] if i in art else [0.0, 1.0] for i in ids]
    index.als = AlsRanker(ids, factors)
    return index, art, other


def test_search_follows_what_the_visitor_liked(catalog_with_taste_model):
    index, art, other = catalog_with_taste_model

    def art_count(liked):
        return sum(p["place_id"] in art for p in index.search("art nature", k=6, liked=liked))

    assert art_count([art[0]]) > art_count([other[0]])
    assert art_count([other[0]]) < art_count([])


def test_search_is_unchanged_without_a_model_or_ratings():
    plain = Catalog()
    assert plain.als is None  # no model file ships until one is trained
    ids = [p["place_id"] for p in plain.search("art nature", k=6)]
    assert ids == [p["place_id"] for p in plain.search("art nature", k=6, liked=["greenway"])]


@pytest.mark.django_db
def test_taste_reads_each_visitors_latest_rating():
    request = SimpleNamespace(session=SimpleNamespace(session_key="s1"))
    for place, liked in [("greenway", True), ("ica", True), ("greenway", False)]:
        PlaceFeedback.objects.create(session_key="s1", place_id=place, liked=liked)
    PlaceFeedback.objects.create(session_key="other", place_id="bpl", liked=True)
    assert views._taste(request, None) == (["ica"], ["greenway"])


@pytest.mark.django_db
@override_settings(AGENT_BACKEND="offline", PLANNER_LIMITS_ENABLED=False)
def test_chat_passes_ratings_to_the_planner_but_does_not_keep_them(client):
    seen = {}

    class Planner:
        index = Catalog()

        def run(self, text, request=None, history=None, preferences=None, candidates=None):
            seen.update(request)
            return {
                "itinerary": None,
                "reply": "ok",
                "preferences": {**request, "budget": 50},
                "tool_calls": [],
            }

    views.get_agent.cache_clear()
    client.get("/")
    client.post(
        "/api/feedback",
        {"place_id": "ica", "place_name": "ICA", "liked": True},
        content_type="application/json",
    )
    with patch.object(views, "get_agent", return_value=Planner()):
        client.post("/api/chat", {"message": "hello"}, content_type="application/json")
    assert seen["liked_places"] == ["ica"]
    assert client.session["preferences"] == {"budget": 50}
    views.get_agent.cache_clear()


@pytest.mark.django_db
def test_export_writes_hashed_visitors_and_latest_ratings():
    PlaceFeedback.objects.create(session_key="secret-session", place_id="ica", liked=False)
    PlaceFeedback.objects.create(session_key="secret-session", place_id="ica", liked=True)
    PlaceFeedback.objects.create(session_key="secret-session", place_id="bpl", liked=False)
    out = io.StringIO()
    call_command("export_interactions", stdout=out, stderr=io.StringIO())
    rows = list(csv.DictReader(io.StringIO(out.getvalue())))
    assert {(r["place_id"], r["rating"]) for r in rows} == {("ica", "5"), ("bpl", "1")}
    assert len({r["user"] for r in rows}) == 1
    assert "secret-session" not in out.getvalue()
