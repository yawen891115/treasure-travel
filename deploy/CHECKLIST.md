# Launch checklist

Everything is click-through on [Render](https://render.com). The default setup costs nothing and needs no API key.

## 1. Put it online (about 15 minutes)

1. In Render: **New → Blueprint**, pick this repository and the branch to deploy.
2. When prompted, fill in:
   - `OPERATOR_NAME` and `CONTACT_EMAIL`: shown on the privacy and terms pages.
   - `DJANGO_SUPERUSER_USERNAME` and `DJANGO_SUPERUSER_PASSWORD` (12+ characters): your staff account, created on first start.
3. Wait for the first deploy. Open the site URL, then `/readyz`; it should answer `{"ready": true}`.
4. Run the check: **GitHub → Actions → Acceptance → Run workflow**, paste the site URL. All lines should say PASS.

At this point the site works with the free rule-based planner. A free Render web service sleeps after 15 minutes without traffic; the first visit then takes about a minute.

## 2. Connect the real services (optional, one at a time)

Keys go in **GitHub → Settings → Secrets and variables → Actions**, never in code or chat. Then run
**Actions → Live check → Run workflow**; the result appears in the run's summary.

**Claude planner (costs money).** Create a key at console.anthropic.com, add a few dollars of credit and set a monthly spend limit.

| Where | Name | Value |
|---|---|---|
| Secret | `ANTHROPIC_API_KEY` | your key |
| Variable | `LLM_MODEL` | a model ID shown in your Anthropic console |
| Variable | `PRICE_IN_PER_MTOK`, `PRICE_OUT_PER_MTOK` | the model's USD price per million input and output tokens |

Run **checks**: it plans one trip with the real model and our validator, and prints tokens and cost. When it says PASS, add the same values to the Render service's **Environment** tab with `AGENT_BACKEND=claude` and `PLANNER_DAILY_BUDGET_USD` (default 5), then redeploy. Only staff accounts can plan until you also set `SIGNUP_ENABLED=1`. To test the live model while signup is closed, add secrets `ACCEPT_USER` and `ACCEPT_PASSWORD` (your staff account) and re-run the Acceptance workflow.

**Google Maps hours and routes.** In console.cloud.google.com create a project, add a billing account (Google gives a monthly free allowance), enable **Places API (New)** and **Routes API**, and create an API key restricted to those two. Save it as secret `GOOGLE_MAPS_API_KEY`.

1. Run **find-place-ids**. It lists each of the 38 places with Google's match, address and distance. Rows marked OK are close and similar in name; look at every row, especially CHECK.
2. Save the confirmed mapping as `app/data/google_place_ids.json` (`{"boston-common": "ChIJ...", ...}`; the run uploads a candidates file) and commit it. Place IDs are the only Google data we may store.
3. Run **checks** again: it fetches live opening hours and a walking route. Then set `MAPS_MODE=google`, `GOOGLE_MAPS_API_KEY` and `GOOGLE_PLACE_IDS_FILE` on Render.

**Taste model (ALS).** Needs visitors' likes, so it starts after launch. Every few weeks: `python app/manage.py export_interactions --out interactions.csv`, then `python training/scripts/train_site_als.py interactions.csv`, and commit `app/data/als_factors.npz`. Ratings older than `RETENTION_DAYS` are purged, so each model reflects recent visitors.

## 3. Before inviting the public

- [ ] Upgrade the database: **free Postgres is deleted 30 days after creation**. Choose a paid plan in the Render dashboard.
- [ ] Have someone qualified review the privacy and terms pages (`app/planner/templates/planner/`). They describe what the code does; they are not legal advice.
- [ ] Decide on email verification and a bot check (for example Cloudflare Turnstile). Signup currently accepts any email; the daily limits cap the damage.
- [ ] Add a custom domain in Render and your domain to `ALLOWED_HOSTS` if you use one.
- [ ] If you run more than one instance, move the `migrate` line in `deploy/start.sh` to a pre-deploy command (a paid-plan feature).
- [ ] Optional: a daily Render Cron Job running `python app/manage.py purge_planner_logs --apply`. The web service already runs it on every start.

## Known limits

- Place data is a catalog of 230 Boston places. Hours of 22 were checked on the venues' own sites on 2026-12-06 and drift with the seasons (re-check before launch and each season). 192 imported outdoor places (Overture Maps) have real names and coordinates, some of them off, and assumed hours. Everything else, and all visit lengths, are estimates.
- Live Google Maps hours and routes (`MAPS_MODE=google`) need a verified place-ID file that this repository does not include.
- The daily budget is a soft cap: requests already running can push a day slightly past it.
- Not load-tested beyond the acceptance run.
