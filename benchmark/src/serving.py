"""Search over the catalog built from the UCSD reviews (research only; the product ships Catalog).

Text-query cold-start serving, distinct from the offline personalized ALS experiment. The query
weights are hand-set, not the validation-tuned ranking model, and no user history is supplied, so
no ALS benefit is claimed here.
"""

import joblib
import numpy as np
import pandas as pd
from scipy import sparse

from agent.constraints import parse_hours
from agent.index import PlaceIndex as _PlaceIndex
from src import config
from src.ranker import zscore_items


class PlaceIndex(_PlaceIndex):
    def __init__(self, artifacts_dir=config.ARTIFACTS, processed_dir=config.DATA_PROCESSED):
        self.places = pd.read_parquet(processed_dir / "places.parquet")
        self.vectorizer = joblib.load(artifacts_dir / "tfidf_vectorizer.joblib")
        self.place_matrix = sparse.load_npz(artifacts_dir / "place_tfidf.npz")
        stats = np.load(artifacts_dir / "item_stats.npz")
        self.pop_z = zscore_items(stats["popularity"])
        self.rating_z = zscore_items(stats["rating"])
        self.hours = [parse_hours(h) for h in self.places["hours"]]
        self.by_id = {gid: i for i, gid in enumerate(self.places["gmap_id"])}
