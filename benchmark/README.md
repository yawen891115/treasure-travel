# Benchmark (research code)

Offline ranking experiments on a 2021 snapshot of public Google Local reviews for Boston (UCSD data, research use only). The data is **not included**, and the website does not use these models.

| Result (Boston, 22,287 users, test = last 2 reviews) | NDCG@5 |
|---|---|
| Popularity only | 0.0311 |
| Popularity + rating + TF-IDF | 0.0334 |
| Same, plus ALS collaborative filtering | 0.0441 |

A second check compares two planners on 200 generated requests: a fixed schedule is feasible 6.5% of the time, the constraint-aware planner 94.0%. That planner enforces the same rules the checker tests, so this is an integration check, not an independent quality study. Full tables are in `results/`.

```bash
pip install -r requirements.txt          # PySpark needs Java 17
python scripts/00_make_fake_data.py      # tiny fake dataset to try the pipeline
python scripts/01_prepare_data.py --state FAKE
python scripts/02_rank_experiments.py
```

Run on real data after downloading it yourself (`scripts/download_public_data.py`, `survey/` for the request-collection form). Fake-data runs write to `results/practice/`, which Git ignores.
