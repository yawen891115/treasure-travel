# Training and evaluation

Offline work behind the website's ranking. PySpark needs Java 17 or newer.

## 1. Train the website's taste model

The site reorders places for visitors who liked or disliked something, using ALS place vectors.

```bash
python app/manage.py export_interactions --out interactions.csv   # visitors are hashed
python training/scripts/train_site_als.py interactions.csv        # writes app/data/als_factors.npz
```

Until that file exists the site ranks without it. The file holds place vectors only, no visitor data; commit it to ship it, or point `ALS_MODEL_FILE` at it.

## 2. Ranking experiments (research)

Run on a 2021 snapshot of public Google Local reviews for Boston (UCSD data, research use only). The data is **not included** and the website does not ship it.

| Result (Boston, 22,287 users, test = last 2 reviews) | NDCG@5 |
|---|---|
| Popularity only | 0.0311 |
| Popularity + rating + TF-IDF | 0.0334 |
| Same, plus ALS collaborative filtering | 0.0441 |

A second check compares two planners on 200 generated requests: a fixed schedule is feasible 6.5% of the time, the constraint-aware planner 94.0%. That planner enforces the same rules the checker tests, so this is an integration check, not an independent quality study. Full tables are in `results/`.

```bash
pip install -r requirements.txt
python scripts/00_make_fake_data.py      # tiny fake dataset to try the pipeline
python scripts/01_prepare_data.py --state FAKE
python scripts/02_rank_experiments.py
```

Run on real data after downloading it yourself (`scripts/download_public_data.py`; `survey/` holds the request-collection form). Fake-data runs write to `results/practice/`, which Git ignores.
