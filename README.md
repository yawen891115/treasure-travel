# Treasure Travel

A day-trip planner. Say who is going, when, your budget and what you like; it returns a schedule where every stop is open when you arrive, the total fits your budget and no walk is longer than you allow. A free rule-based planner works offline, and an optional Claude agent builds plans with tools and is checked by the same validator.

**[Live demo](https://claude.ai/artifact/8EVqRbsWzXnT6ukGgxUGA4)** (rule-based planner over 38 Boston places; source in [demo/](demo/)).

*Written in 2026 for the 2024–25 Treasure Travel project; no usage data from the original launch is included.*

```bash
pip install -r app/requirements.txt
python app/manage.py migrate
python app/manage.py runserver        # http://127.0.0.1:8000
```

Set `AGENT_BACKEND=claude` and the keys in `.env.example` for the live model.

| Folder | What |
|---|---|
| `app/` | Django site and planner: agent, validator, accounts, rate limits, daily budget, privacy and terms pages |
| `demo/` | The one-page demo |
| `deploy/` | Dockerfile and `CHECKLIST.md` for a Render launch (`render.yaml` in the root) |
| `benchmark/` | Research code: ranking experiments on 2021 review data |
| `mobile/` | Expo prototype |

## Tests

`pytest`, `python app/manage.py test planner` and `cd demo && npm test` run in CI. After a deploy, the Acceptance workflow signs up a throwaway member, plans a trip, rates a stop and deletes the account.

## Limits

- The catalog is 38 hand-written Boston places; hours, prices and visit lengths are estimates.
- The ranking benchmark used a 2021 snapshot of review data that is not included; the site does not use it.
- Live Google Maps hours and routes need a verified place-ID file that is not included.
- The AI planner and a public launch have not been run here: no API key or hosting account was available. See `deploy/CHECKLIST.md`.
