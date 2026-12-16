# Deploying AdShield FYP2

FYP2 deploys exactly like FYP1 (backend on Render, frontend on Vercel,
Postgres on Render). Every FYP2 setting is optional and defaults to safe
behaviour, so an FYP1 deployment keeps working if you only push the code.
New tables are created automatically by `db.create_all()` at start-up; no
existing FYP1 table or column is changed.

## 0. Before anything: check the FYP1 secrets

The FYP1 backend archive and its GitHub repo contained a `.env` (the UTF-16
`.gitignore` was ignored by git). It holds a local database password and the
placeholder `SECRET_KEY`/`JWT_SECRET_KEY` values. FYP2 removed it from the
code. Do this first:

1. If that database password is used anywhere else (including Render),
   change it there.
2. Make sure Render's `SECRET_KEY` and `JWT_SECRET_KEY` are long random
   values (at least 32 characters), never the placeholders:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
   Changing them logs every user out once; that is expected.
3. If the FYP1 repository is public, either make it private or remove `.env`
   from its history (`git filter-repo --path .env --invert-paths`). This was
   not done for you because it rewrites a repository you own.

In production (`APP_ENV=production`) FYP2 refuses to start with placeholder
or short secrets, so a missed step shows up immediately in the Render log.

## 1. Backend on Render

Option A, Blueprint: push the repo to GitHub, Render → **New → Blueprint**,
pick the repo. `render.yaml` creates the web service with generated
`SECRET_KEY`, `JWT_SECRET_KEY` and `INGEST_TOKEN_SECRET`, and asks you for
the rest.

Option B, keep the FYP1 service: set **Root directory** `backend`, build
command `pip install -r requirements.txt && python scripts/download_geolite2.py`,
start command `gunicorn -k eventlet -w 1 run:app --bind 0.0.0.0:$PORT`,
and environment variable `PYTHON_VERSION=3.13.18`.

Keep exactly one worker (`-w 1`): Socket.IO rooms and the rate-limit
counters are in memory. Use `RATELIMIT_STORAGE_URI=redis://...` if you ever
scale out.

### Environment variables

Required (same as FYP1): `DATABASE_URL`, `SECRET_KEY`, `JWT_SECRET_KEY`,
`FRONTEND_ORIGIN` (your Vercel URL), `PUBLIC_BASE_URL` (the backend URL,
used in the tracking snippet), `APP_ENV=production`.

FYP2, recommended:

| Variable | Value | Why |
|---|---|---|
| `PUBLIC_API_URL` | backend URL | OAuth redirect URIs |
| `INGEST_TOKEN_SECRET` | random | signs the tracking tokens |
| `INGEST_TOKEN_MODE` | `soft` first, `enforce` after a week | see SECURITY.md §3 |
| `AD_TOKEN_ENCRYPTION_KEY` | Fernet key | encrypts stored Google/Meta tokens |
| `MAXMIND_ACCOUNT_ID`, `MAXMIND_LICENSE_KEY` | from MaxMind | attack map |
| `ALERT_TRANSPORT` + n8n keys | see integrations/n8n/README.md | WhatsApp/Telegram alerts |

Full list with comments: `backend/.env.example`. Never put real values in a
committed file (Rules.md #11).

Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

### Checks after deploying

1. `GET /api/health` returns ok.
2. Set `DEBUG_IP_ENDPOINT=true` briefly, open `/api/debug/ip` from your
   phone on mobile data, confirm `resolved_client_ip` is your phone's real
   public IP and not a Cloudflare or Render address, then set it back to
   `false`. If it shows a proxy address, add that range to
   `TRUSTED_PROXY_CIDRS`.
3. Dashboard → **ML risk** shows the model version and its metrics.
4. Spoof check against the live service: send
   `curl -X POST https://<backend>/api/honeypot -H 'X-Forwarded-For: 203.0.113.10' -H 'Content-Type: application/json' -d '{"site_id":"<your site id>","session_key":"spooftest","field_name":"trap_link"}'`
   and confirm the dashboard's blocklist shows your own IP, not 203.0.113.10.
   Unblock yourself afterwards. (`docs/evidence/spoof_demo.sh` is the local,
   before/after version of the same test.)

## 2. Frontend on Vercel

No change from FYP1: root directory `frontend`, framework Vite,
`VITE_API_BASE_URL=https://<backend>`. `vercel.json` already handles SPA
routing. FYP2 only adds the `leaflet` package, installed by `npm install`.

## 3. Attack map (MaxMind GeoLite2, free)

1. Create a free account at https://www.maxmind.com/en/geolite2/signup.
2. **Manage license keys → Generate new license key**.
3. Set `MAXMIND_ACCOUNT_ID` and `MAXMIND_LICENSE_KEY` on Render. The build
   command downloads `GeoLite2-City.mmdb` into `backend/data/` (it is
   git-ignored; MaxMind's licence does not allow redistributing it).
4. GeoLite2 terms require attribution, which the map shows, and a database
   refresh at least every 30 days: redeploying the service does this.

Without a key the map shows "GeoIP database not installed" and everything
else works.

## 4. Google Ads (Phase 5)

The code supports three modes via `AD_PLATFORM_MODE`:

- `mock` (default): no network calls; a fake "connection" lets you demo the
  whole flow, and every attempt is still written to the audit log.
- `sandbox`: real OAuth and real API calls against a **Google Ads test
  account** (no real ads, no spend).
- `live`: a real store owner's account. Only with that owner's written
  consent (Rules.md #11).

Steps for sandbox:

1. Create a Google Ads **manager (MCC) account**, then inside it a **test
   manager account** (https://developers.google.com/google-ads/api/docs/best-practices/test-accounts).
2. In the production manager account: **Admin → API Center** → copy the
   developer token. A newly issued token at "Test account access" level
   works against test accounts immediately.
3. Google Cloud Console → new project → enable **Google Ads API** →
   **OAuth consent screen** (External, add yourself as test user) →
   **Credentials → OAuth client ID** (Web application) with redirect URI
   `https://<backend>/api/integrations/google_ads/callback`.
4. Set `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_OAUTH_CLIENT_ID`,
   `GOOGLE_OAUTH_CLIENT_SECRET`, `AD_PLATFORM_MODE=sandbox`.
5. Dashboard → Integrations → Google Ads → **Connect**, sign in with the
   test account, choose the customer id and the campaign(s).
6. Trigger a honeypot hit (the FYP1 demo bot script). The audit log shows
   the attempt; in the test account's campaign **Settings → IP exclusions**
   the IP should appear. Take a screenshot: that is Phase 5's evidence.

Only honeypot-confirmed detections are ever sent. ML-flagged sessions are
never pushed to an ad platform.

## 5. Meta (Phase 5)

Meta's Marketing API has **no IP-exclusion feature** (documented deviation,
see the report). AdShield instead sends each confirmed bot as a Conversions
API event (`AdShieldInvalidTraffic`) to the store's Pixel, keeps a Website
Custom Audience built from that event, and adds the audience to the chosen
ad sets' `excluded_custom_audiences`.

1. https://developers.facebook.com → **My Apps → Create app** (type
   Business). Add the **Marketing API** product.
2. Facebook Login → Settings → Valid OAuth redirect URI:
   `https://<backend>/api/integrations/meta/callback`.
3. Set `META_APP_ID`, `META_APP_SECRET`.
4. For sandbox: Events Manager → your Pixel → **Test events** → copy the
   test code into `META_TEST_EVENT_CODE` and set `AD_PLATFORM_MODE=sandbox`.
   Events then appear only in the Test events tab.
5. Dashboard → Integrations → Meta → **Connect**, then enter the Pixel id,
   ad account id and ad set ids.
6. Evidence for the report: a screenshot of the event in Test events and the
   audience listed as excluded in the ad set's Audience section.

While the app is in Development mode, only people with a role on the app can
connect, which is enough for an FYP demo. Public use needs Meta App Review.

## 6. n8n alerts and weekly report

See `integrations/n8n/README.md`.

## 7. Updating the model

The deployed app loads `backend/app/ml/artifacts/model.ubj` and
`model_meta.json` and never trains at start-up, so every restart gives the
same predictions. To retrain, see `backend/ml/README.md`, then commit the
new artifacts.
