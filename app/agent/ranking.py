"""Personal taste ranking from ALS item vectors.

`training/scripts/train_site_als.py` trains the vectors with PySpark ALS on the site's own likes
and dislikes. The website only needs numpy to use them: a visitor's taste vector is solved from
the places they rated (ridge regression against the item vectors, the standard way to score a
user ALS has not seen), and every place is scored by its dot product with that vector.
"""

from pathlib import Path

import numpy as np


class AlsRanker:
    def __init__(self, item_ids, item_factors, reg=0.5):
        self.row = {pid: i for i, pid in enumerate(item_ids)}
        self.factors = np.asarray(item_factors, dtype=np.float32)
        self.reg = reg

    @classmethod
    def load(cls, path):
        """The ranker saved at ``path``, or None while no model has been trained."""
        path = Path(path)
        if not path.exists():
            return None
        data = np.load(path, allow_pickle=False)
        return cls([str(pid) for pid in data["item_ids"]], data["item_factors"])

    def save(self, path):
        ids = np.array(list(self.row))
        np.savez_compressed(path, item_ids=ids, item_factors=self.factors)

    def scores(self, liked=(), disliked=()):
        """A standardised score per item in factor order, or None if no rated place is known."""
        rows, target = [], []
        for place_ids, sign in ((liked, 1.0), (disliked, -1.0)):
            rows += [self.row[p] for p in place_ids if p in self.row]
            target += [sign] * sum(p in self.row for p in place_ids)
        if not rows:
            return None
        rated = self.factors[rows]
        taste = np.linalg.solve(
            rated.T @ rated + self.reg * np.eye(rated.shape[1]), rated.T @ np.array(target)
        )
        raw = self.factors @ taste
        return (raw - raw.mean()) / (raw.std() + 1e-9)

    def scores_for(self, place_ids, liked=(), disliked=()):
        """Scores aligned with ``place_ids`` (catalog order); 0 for places the model lacks."""
        scores = self.scores(liked, disliked)
        out = np.zeros(len(place_ids), dtype=np.float32)
        if scores is not None:
            for i, pid in enumerate(place_ids):
                if pid in self.row:
                    out[i] = scores[self.row[pid]]
        return out
