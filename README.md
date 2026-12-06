# Treasure Travel

A Boston day-trip planner. Say who is going, when, your budget and what you like; it returns a schedule where every stop is open when you arrive, the total fits your budget and no walk is longer than you allow.

**[Live demo](https://claude.ai/artifact/8EVqRbsWzXnT6ukGgxUGA4)** (static page, 38 Boston places; source in [demo/](demo/)).

*Written in 2026 for the 2024–25 Treasure Travel project; no usage data from the original launch is included.*

```bash
pip install -r app/requirements.txt
python app/manage.py migrate
python app/manage.py runserver        # http://127.0.0.1:8000
```

## How a plan is made

1. **Rank** places for what you asked: TF-IDF text match, popularity and rating, plus your taste (ALS) once you have liked or disliked a place.
2. **Plan** stops in order, skipping any that are closed, too far or over budget. A free rule-based planner does this; an optional Claude agent can do it with tools instead.
3. **Check** the plan with an independent validator (hours, budget, travel time) before showing it.

## What is in the repository

| Folder | What |
|---|---|
| `app/` | The Django website and the planner: ranking, planner, validator, accounts, rate limits, daily budget, privacy and terms pages |
| `training/` | Trains and evaluates the ranking model (PySpark ALS), and the experiments behind the numbers below |
| `demo/` | The one-page static demo |
| `deploy/` | Dockerfile and `CHECKLIST.md` for a Render launch (`render.yaml` in the root) |

Ranking experiment (Boston, 22,287 users, last 2 reviews held out): popularity only NDCG@5 0.0311, plus rating and TF-IDF 0.0334, plus ALS 0.0441. Details in [training/](training/).

## Tests

```bash
pip install -r requirements-dev.txt
pytest                      # website and training tests
cd demo && npm ci && npm test
```

After a deploy, the Acceptance workflow signs up a throwaway member, plans a trip, rates a stop and deletes the account.

## Which parts use real data or live services

| Part | Today | To make it live |
|---|---|---|
| Rule-based planner | Works, free | None |
| Place data | 230 Boston places in `app/data/boston_places.json`. 38 are hand-picked sights: 22 have hours checked on the venue's own site on 2026-12-06 (16 also prices), the other 16 are estimates. 192 outdoor places (parks, squares, monuments) are imported from Overture Maps with real names and coordinates but assumed hours (`app/scripts/import_overture.py`). Visit lengths are always estimates | Hours change by season: re-check before relying on them (`verified`, `source` and `checked` say what and when) |
| Claude planner | Code and tests done; not yet run against the real model | Set `ANTHROPIC_API_KEY`, then run the **Live check** workflow (see `deploy/CHECKLIST.md`) |
| Google Maps hours and routes | Code and tests done; not yet run live | Set `GOOGLE_MAPS_API_KEY`, run **Live check → find-place-ids**, confirm the matches |
| ALS taste ranking | Wired into search; inactive until a model file exists | After launch: `manage.py export_interactions`, then `training/scripts/train_site_als.py` |

The ranking experiments used a 2021 snapshot of review data that is not included, and the website does not ship it. See [NOTICE.md](NOTICE.md).
