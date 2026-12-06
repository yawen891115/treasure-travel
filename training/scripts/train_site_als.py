"""Train the website's taste model with PySpark ALS (needs Java 17 or newer).

    python app/manage.py export_interactions --out interactions.csv
    python training/scripts/train_site_als.py interactions.csv

Writes app/data/als_factors.npz (place vectors only, no visitor data). The website loads it at
start-up and uses it to reorder places for visitors who have liked or disliked something.
Commit the file to ship it, or point ALS_MODEL_FILE at it.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
from agent.index import ALS_MODEL_FILE  # noqa: E402
from agent.ranking import AlsRanker  # noqa: E402
from src.als_spark import train_als  # noqa: E402


def train_from_ratings(ratings, rank=8, reg=0.1, alpha=10.0, iterations=12):
    """ratings: DataFrame with user, place_id, rating (1-5). Returns an AlsRanker."""
    users = {u: i for i, u in enumerate(sorted(ratings["user"].unique()))}
    places = sorted(ratings["place_id"].unique())
    items = {p: i for i, p in enumerate(places)}
    train = pd.DataFrame(
        {
            "user_idx": ratings["user"].map(users),
            "item_idx": ratings["place_id"].map(items),
            "rating": ratings["rating"].astype(float),
        }
    )
    _, item_factors = train_als(
        train, len(users), len(items), rank=rank, reg=reg, alpha=alpha, iterations=iterations
    )
    return AlsRanker(places, item_factors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("interactions", help="CSV from `manage.py export_interactions`")
    parser.add_argument("--out", default=str(ALS_MODEL_FILE))
    parser.add_argument("--rank", type=int, default=8)
    args = parser.parse_args()
    data = pd.read_csv(args.interactions)
    if data["user"].nunique() < 2 or len(data) < 2:
        sys.exit("Need ratings from at least two visitors to train.")
    model = train_from_ratings(data, rank=args.rank)
    model.save(args.out)
    print(f"Saved {len(model.row)} place vectors (rank {args.rank}) to {args.out}")
