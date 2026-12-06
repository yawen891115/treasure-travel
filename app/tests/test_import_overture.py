"""The Overture import keeps real outdoor places and drops the noise in the source data."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_overture as imp  # noqa: E402
from agent.index import DEFAULT_CATALOG  # noqa: E402


def row(name, category="park", lat=42.36, lng=-71.07, **kw):
    base = {
        "id": "abcdef0123456789" + name[:4].ljust(4, "x"),
        "name": name,
        "category": category,
        "status": "open",
        "confidence": 0.95,
        "lat": lat,
        "lng": lng,
        "locality": "Boston",
        "datasets": 3,
    }
    return {**base, **kw}


CURATED = [{"name": "Boston Common", "lat": 42.3551, "lng": -71.0657}]


def names(rows):
    return [p["name"] for p in imp.select(rows, CURATED)]


def test_a_park_becomes_a_free_outdoor_place_marked_unverified():
    (place,) = imp.select([row("Bremen Street Park")], CURATED)
    assert place["id"].startswith("ov-") and place["overture_id"].startswith("abcdef")
    assert place["tags"] == ["nature"] and place["cost_per_person"] == 0
    assert (place["open"], place["close"]) == imp.OUTDOOR_HOURS
    assert place["verified"] == [] and "assumption" in place["note"]


def test_noise_in_the_source_is_dropped():
    rows = [
        row("Gables Seaport Apartments", "monument"),  # a building, not a landmark
        row("Quincy Memorials Group", "monument"),  # a business
        row("Smith Field"),  # sports ground
        row("Far Away Park", lat=42.20),  # outside the walkable core
        row("Doubtful Park", confidence=0.5),
        row("Closed Park", status="permanently_closed"),
        row("Pocket Park", datasets=2),  # parks need three sources
        row("Cafe Nero", "coffee_shop"),  # kinds we do not import
        row("Museum of Science", "museum"),
        row("Emoji Park 🏏"),
        row("Good Park"),
    ]
    assert names(rows) == ["Good Park"]


def test_places_the_catalog_already_has_are_not_added_again():
    rows = [
        row("Boston Common Park", lat=42.3600),  # same name as a hand-checked place, far pin
        row("Frog Pond Green", lat=42.3553, lng=-71.0660),  # right beside one
        row("Elsewhere Park", lat=42.3480),
    ]
    assert names(rows) == ["Elsewhere Park"]


def test_the_same_place_listed_twice_is_added_once():
    rows = [
        row("Holocaust Memorial", "monument"),
        row("The Holocaust Memorial", "monument", lat=42.3605),
    ]
    assert len(imp.select(rows, CURATED)) == 1


def test_merge_replaces_old_imports_and_keeps_hand_checked_places():
    catalog = {"places": [{"id": "gardner"}, {"id": "ov-old", "overture_id": "old"}]}
    merged = imp.merge(catalog, [{"id": "ov-new", "overture_id": "new"}], "2026-11-18.0")
    assert [p["id"] for p in merged["places"]] == ["gardner", "ov-new"]
    assert merged["overture_release"] == "2026-11-18.0"


def test_the_shipped_catalog_has_imported_places_inside_the_core_and_no_clones():
    places = json.loads(DEFAULT_CATALOG.read_text())["places"]
    imported = [p for p in places if "overture_id" in p]
    assert len(imported) > 100
    for p in imported:
        assert imp.BBOX["south"] <= p["lat"] <= imp.BBOX["north"]
        assert imp.BBOX["west"] <= p["lng"] <= imp.BBOX["east"]
        assert p["verified"] == [] and p["cost_per_person"] == 0
    assert len({(p["name"].lower()) for p in imported}) > 0.97 * len(imported)
