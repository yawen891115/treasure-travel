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

## 2. Turn on the live AI planner (costs money)

Add these in the Render service's **Environment** tab, then redeploy:

| Variable | Value |
|---|---|
| `AGENT_BACKEND` | `claude` |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | from your Anthropic account |
| `PRICE_IN_PER_MTOK`, `PRICE_OUT_PER_MTOK` | the model's USD price per million input and output tokens |
| `PLANNER_DAILY_BUDGET_USD` | the most you accept to spend per day (default 5) |

Also set a monthly spend limit in the Anthropic console. The in-app budget is an estimate and counts model tokens only.

Only staff accounts can plan until you also set `SIGNUP_ENABLED=1`. To test the live model while signup is closed, add repository secrets `ACCEPT_USER` and `ACCEPT_PASSWORD` (your staff account) and re-run the Acceptance workflow.

## 3. Before inviting the public

- [ ] Upgrade the database: **free Postgres is deleted 30 days after creation**. Choose a paid plan in the Render dashboard.
- [ ] Have someone qualified review the privacy and terms pages (`app/planner/templates/planner/`). They describe what the code does; they are not legal advice.
- [ ] Decide on email verification and a bot check (for example Cloudflare Turnstile). Signup currently accepts any email; the daily limits cap the damage.
- [ ] Add a custom domain in Render and your domain to `ALLOWED_HOSTS` if you use one.
- [ ] If you run more than one instance, move the `migrate` line in `deploy/start.sh` to a pre-deploy command (a paid-plan feature).
- [ ] Optional: a daily Render Cron Job running `python app/manage.py purge_planner_logs --apply`. The web service already runs it on every start.

## Known limits

- Place data is a hand-written catalog of 38 Boston places; hours, prices and visit lengths are estimates.
- Live Google Maps hours and routes (`MAPS_MODE=google`) need a verified place-ID file that this repository does not include.
- The daily budget is a soft cap: requests already running can push a day slightly past it.
- Not load-tested beyond the acceptance run.
