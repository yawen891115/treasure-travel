"""Find the Google place ID of each catalog place, for you to check by eye.

    GOOGLE_MAPS_API_KEY=... python app/scripts/find_place_ids.py

For every place it asks Google (Places API, Text Search) for the place with that name near our
coordinates, and prints the best match with its address and how far it is from our point. Rows
that are close and similar in name are marked OK; the rest say CHECK. Save the confirmed mapping
as app/data/google_place_ids.json and set GOOGLE_PLACE_IDS_FILE to that path.
"""

import difflib
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.constraints import haversine_km  # noqa: E402
from agent.index import DEFAULT_CATALOG  # noqa: E402

SEARCH = "https://places.googleapis.com/v1/places:searchText"
FIELDS = "places.id,places.displayName,places.formattedAddress,places.location"
MAX_METRES = 250
MIN_NAME_SIMILARITY = 0.5


def best_match(place, results):
    """The result nearest our coordinates: (google_id, name, address, metres, name_similarity)."""
    scored = []
    for r in results:
        loc = r["location"]
        metres = 1000 * haversine_km(place["lat"], place["lng"], loc["latitude"], loc["longitude"])
        name = r["displayName"]["text"]
        similarity = difflib.SequenceMatcher(None, place["name"].lower(), name.lower()).ratio()
        scored.append((r["id"], name, r.get("formattedAddress", ""), round(metres), similarity))
    return min(scored, key=lambda row: row[3], default=None)


def is_ok(match):
    return match is not None and match[3] <= MAX_METRES and match[4] >= MIN_NAME_SIMILARITY


def search(place, key, session):
    body = {
        "textQuery": f"{place['name']}, Boston, MA",
        "maxResultCount": 3,
        "locationBias": {
            "circle": {
                "center": {"latitude": place["lat"], "longitude": place["lng"]},
                "radius": 500.0,
            }
        },
    }
    headers = {"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS}
    response = session.post(SEARCH, json=body, headers=headers, timeout=15)
    response.raise_for_status()
    return response.json().get("places", [])


if __name__ == "__main__":
    key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not key:
        sys.exit("Set GOOGLE_MAPS_API_KEY.")
    places = json.loads(DEFAULT_CATALOG.read_text())["places"]
    session, confirmed = requests.Session(), {}
    print("| status | our name | Google's name | address | metres |\n|---|---|---|---|---|")
    for place in places:
        match = best_match(place, search(place, key, session))
        if match is None:
            print(f"| CHECK | {place['name']} | (no result) | | |")
            continue
        status = "OK" if is_ok(match) else "CHECK"
        if status == "OK":
            confirmed[place["id"]] = match[0]
        print(f"| {status} | {place['name']} | {match[1]} | {match[2]} | {match[3]} |")
    out = Path("google_place_ids.candidates.json")
    out.write_text(json.dumps(confirmed, indent=1) + "\n")
    print(f"\n{len(confirmed)} of {len(places)} places matched; written to {out}")
