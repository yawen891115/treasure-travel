"""Train the site's taste model with real PySpark on a small synthetic crowd (needs Java)."""

import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pyspark")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from train_site_als import train_from_ratings  # noqa: E402


def two_taste_groups(n_users=30):
    """Visitors in group A like a1-a4 and dislike b1-b4; group B is the opposite."""
    rows = []
    for u in range(n_users):
        likes, dislikes = ("a", "b") if u % 2 == 0 else ("b", "a")
        rows += [(f"u{u}", f"{likes}{i}", 5) for i in range(1, 5)]
        rows += [(f"u{u}", f"{dislikes}{i}", 1) for i in range(1, 5)]
    return pd.DataFrame(rows, columns=["user", "place_id", "rating"])


def test_spark_model_learns_which_places_go_together(tmp_path):
    model = train_from_ratings(two_taste_groups(), rank=4, iterations=8)
    model.save(tmp_path / "als.npz")
    scores = model.scores_for(["a1", "a2", "b1", "b2"], liked=["a3"])
    assert scores[:2].min() > scores[2:].max()  # a3's likes pull a1, a2 above b1, b2
    other = model.scores_for(["a1", "a2", "b1", "b2"], liked=["b3"])
    assert other[2:].min() > other[:2].max()
