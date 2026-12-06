"""The place catalog the planner searches: text search over places, with hours and costs.

``Catalog`` loads the curated Boston places in ``app/data/boston_places.json`` (our own data, so
the product can ship it). ``PlaceIndex`` is the shared search logic; the research code
subclasses it to search a catalog built from the UCSD reviews (``training/src/serving.py``).
"""

import difflib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from sklearn.preprocessing import normalize

from agent.constraints import DAYS, estimate_travel_minutes, is_open, parse_hours, place_cost
from agent.ranking import AlsRanker

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_CATALOG = DATA_DIR / "boston_places.json"
# Item vectors from training/scripts/train_site_als.py; absent until a model has been trained.
ALS_MODEL_FILE = Path(os.environ.get("ALS_MODEL_FILE") or DATA_DIR / "als_factors.npz")

# Relevance first; popularity, rating and the visitor's own taste (ALS) only reorder near-ties.
# Hand-set: there is no labelled query-to-place data to tune them on.
# "checked" lifts the hand-checked places over the imported ones, which carry no popularity signal
# and would otherwise crowd the well-known sights out of short queries like "history".
QUERY_WEIGHTS = {"match": 1.0, "pop": 0.15, "rating": 0.10, "als": 0.25, "checked": 0.5}


class PlaceIndex:
    """Search over ``places`` (one row per place). Subclasses fill in the attributes below."""

    checked = 0.0  # 1.0 per place the catalog lists as hand-checked; the base index has none

    places: pd.DataFrame  # gmap_id, name, categories, price, lat, lng, hours
    vectorizer: TfidfVectorizer
    place_matrix: object  # L2-normalised TF-IDF rows, one per place
    pop_z: np.ndarray
    rating_z: np.ndarray
    hours: list
    by_id: dict
    als: AlsRanker | None = None  # personal taste model, if one has been trained

    def _taste(self, liked, disliked):
        """How well each place fits what this visitor liked; zeros without a model or ratings."""
        if self.als is None:
            return np.zeros(len(self.places))
        return self.als.scores_for(self.places["gmap_id"].tolist(), liked, disliked)

    def find_by_name(self, name):
        """Look a place up by (part of) its name, e.g. 'Museum of Fine Arts'. None if no match."""
        names = self.places["name"]
        exact = names[names.str.lower() == str(name).strip().lower()]
        if len(exact):
            return self.describe(int(exact.index[0]))
        hits = names[names.str.contains(str(name).strip(), case=False, regex=False)]
        if len(hits):
            return self.describe(int(hits.index[0]))
        close = difflib.get_close_matches(str(name), names.tolist(), n=1, cutoff=0.6)
        return self.describe(int(names[names == close[0]].index[0])) if close else None

    def describe(self, item):
        row = self.places.iloc[item]
        return {
            "place_id": row["gmap_id"],
            "name": row["name"],
            "categories": row["categories"],
            "price_level": row["price"] or "unknown",
            "est_cost_per_person": place_cost(row),
            "lat": round(float(row["lat"]), 5),
            "lng": round(float(row["lng"]), 5),
        }

    def search(
        self,
        query,
        near=None,
        max_minutes=None,
        mode="walk",
        k=8,
        exclude=(),
        weekday=None,
        start_min=None,
        visit_min=60,
        liked=(),
        disliked=(),
    ):
        """Rank places for a text query; optionally only places near a point / open at a time.

        ``liked`` / ``disliked`` are place ids the visitor rated; they tilt the order when an ALS
        model is loaded and are ignored otherwise.
        """
        if k <= 0:
            return []
        q = normalize(self.vectorizer.transform([query]))
        match = (self.place_matrix @ q.T).toarray().ravel()  # cosine similarity, 0..1
        w = QUERY_WEIGHTS
        score = (
            w["match"] * match / (match.max() + 1e-9)
            + w["pop"] * np.clip(self.pop_z, -2, 2)
            + w["rating"] * np.clip(self.rating_z, -2, 2)
            + w["als"] * np.clip(self._taste(liked, disliked), -2, 2)
            + w["checked"] * self.checked
        )
        excluded = {self.by_id[p] for p in exclude if p in self.by_id}
        results = []
        for item in np.argsort(-score):
            if item in excluded or match[item] <= 0:
                continue
            if near is not None and max_minutes is not None:
                minutes = estimate_travel_minutes(
                    near[0],
                    near[1],
                    self.places["lat"].iat[item],
                    self.places["lng"].iat[item],
                    mode,
                )
                if minutes > max_minutes:
                    continue
            if weekday is not None and start_min is not None:
                if is_open(self.hours[item], weekday, start_min, start_min + visit_min) is False:
                    continue
            results.append(self.describe(item))
            if len(results) == k:
                break
        return results


def weekly_hours(place):
    """[["Monday", "10:00-17:00"], ...]: the usual window, with the place's per-day exceptions."""
    usual = f"{place['open']}-{place['close']}"
    exceptions = place.get("hours_by_day", {})
    return [[day.title(), exceptions.get(day[:3], usual)] for day in DAYS]


class Catalog(PlaceIndex):
    """The curated Boston places; each records what was checked on its official page."""

    def __init__(self, path=DEFAULT_CATALOG):
        data = json.loads(Path(path).read_text())
        rows = [
            {
                "gmap_id": p["id"],
                "name": p["name"],
                "categories": ", ".join(p["tags"]),
                "price": "",
                "lat": p["lat"],
                "lng": p["lng"],
                "hours": weekly_hours(p),
                "cost": float(p["cost_per_person"]),
                "visit_minutes": int(p["visit_minutes"]),
                "area": p["area"],
                "description": p["description"],
            }
            for p in data["places"]
        ]
        self.places = pd.DataFrame(rows)
        self.origins = data["origins"]
        self.city = data["city"]
        text = (
            self.places["name"]
            + " "
            + self.places["categories"]
            + " "
            + self.places["area"]
            + " "
            + self.places["description"]
        )
        self.vectorizer = TfidfVectorizer(stop_words="english", sublinear_tf=True)
        self.place_matrix = self.vectorizer.fit_transform(text)
        self.pop_z = np.zeros(len(rows))  # the curated list has no popularity or rating signal
        self.checked = np.array([0.0 if "overture_id" in p else 1.0 for p in data["places"]])
        self.rating_z = np.zeros(len(rows))
        self.hours = [parse_hours(h) for h in self.places["hours"]]
        self.by_id = {pid: i for i, pid in enumerate(self.places["gmap_id"])}
        self.als = AlsRanker.load(ALS_MODEL_FILE)
