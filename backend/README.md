# AdShield AI — Backend (FYP1)

Flask + MySQL backend for AdShield AI. Built to connect to your existing
`adshield-frontend` with zero frontend changes — see "Deviations from the
original docs" below for the two places this backend follows the frontend's
already-built contract instead of the original PRD/Phases wording.

## 1. Requirements

- Python 3.10+
- A running MySQL server (local install, XAMPP/WAMP, or Docker)
- Node/npm for the frontend (already set up on your side)

## 2. Setup

```bash
cd adshield-backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# edit .env: set DATABASE_URL to your MySQL credentials
```

### If customers need to install the tracking script (not just local testing)

Set `PUBLIC_BASE_URL` in `.env` to your current public tunnel URL (e.g. a
Cloudflare Tunnel address — see "Making this reachable by real visitors"
below) or real domain, if you have one. Every customer's "Script" snippet
on their dashboard uses this address. **Update it every time your tunnel
URL changes** — quick tunnels aren't permanent and get a new random address
each restart. Leave it blank only if you're just testing locally on your
own machine (falls back to `127.0.0.1:5000`, which won't work for anyone
else).

### Making this reachable by real visitors (not just your own machine)

`127.0.0.1:5000` only means "this computer" — nobody else's browser can
reach it. To let real visitors on a live site trigger tracking, expose
your backend publicly with **Cloudflare Tunnel** (free, no interstitial
warning page — ngrok's free tier was tried first and rejected specifically
because its warning page silently blocks a `<script src>` tag's first
request on any browser that hasn't clicked through it before; see Known
Issues below):

```powershell
# one-time setup
winget install --id Cloudflare.cloudflared

# each time you want to go live:
cloudflared tunnel --url http://localhost:5000
```

Copy the `https://....trycloudflare.com` URL it prints, set it as
`PUBLIC_BASE_URL` in `.env`, restart the backend, and every customer's
"Script" button will now generate a snippet pointing at that address.

### Create the MySQL database

```sql
CREATE DATABASE adshield_db CHARACTER SET utf8mb4;
CREATE USER 'adshield_user'@'localhost' IDENTIFIED BY 'password';
GRANT ALL PRIVILEGES ON adshield_db.* TO 'adshield_user'@'localhost';
FLUSH PRIVILEGES;
```

Update `DATABASE_URL` in `.env` to match whatever user/password/db name you
actually used. Tables are created automatically on first run (`db.create_all()`
in `app/__init__.py`) — no separate migration step needed for FYP1.

### Email (OTP delivery)

Leave `MAIL_USERNAME`/`MAIL_PASSWORD` blank for local dev — the OTP will be
logged to the server console **and** returned in the API response as
`devOtp` (because `EXPOSE_DEV_OTP=true` in `.env.example`). Your frontend's
`VerifyOtp.jsx` already knows how to read `devOtp` and prefill it.

To send real emails: fill in `MAIL_USERNAME`/`MAIL_PASSWORD` with an SMTP
account (e.g. a Gmail address + [app password](https://myaccount.google.com/apppasswords)),
and set `EXPOSE_DEV_OTP=false` before you submit / demo for real.

## 3. Running it

```bash
python3 run.py
```

Backend runs at `http://127.0.0.1:5000`. Your frontend's `vite.config.js`
already proxies `/api`, `/health`, `/socket.io` (and an unused `/tracker.js`
entry — harmless leftover, doesn't affect anything since the install
snippet always points straight at the backend's own address, never through
the frontend) to this
exact address — so `npm run dev` in the frontend folder should work against
this backend with no frontend config changes.

**Note:** the dev server does *not* auto-reload on code changes
(`use_reloader=False` — required for eventlet's monkey-patching to behave
correctly; see #6 below). After editing backend code, stop the server
(`Ctrl+C`) and run `python run.py`/`python3 run.py` again.

## 4. Running tests

```bash
python3 -m pytest tests/ -v
```

20 tests, all passing: auth flow (signup/verify/resend/login, including
expired/invalid OTP), honeypot LOGGED-vs-DETECTED (including duplicate
debounce and malformed requests), and tracking/dashboard endpoints.

Tests use SQLite in-memory (`app/config.py::TestConfig`) purely so the suite
runs without a MySQL server present — this does not affect the app's real
config, which stays MySQL-only per Rules.md.

## 5. API surface

| Endpoint | Method | Auth | Notes |
|---|---|---|---|
| `/api/health` | GET | none | |
| `/api/auth/signup` | POST | none | `{storeName, email, platform, password}` — returns `accessToken`+`user` directly, account is auto-verified (see #6 below) |
| `/api/auth/login` | POST | none | `{email, password}` |
| `/api/dashboard/summary` | GET | Bearer JWT | 24h traffic/fraud summary |
| `/api/dashboard/events` | GET | Bearer JWT | recent event feed |
| `/api/dashboard/script` | GET | Bearer JWT | returns the install snippet |
| `/api/dashboard/blocklist` | GET | Bearer JWT | list blocked IPs for this account |
| `/api/dashboard/blocklist` | POST | Bearer JWT | manually block an IP — `{"ip": "1.2.3.4"}` |
| `/api/dashboard/blocklist/<id>` | DELETE | Bearer JWT | unblock |
| `/embed.js` | GET | none | served to client stores (renamed from `/tracker.js` — see #6) |
| `/api/event` | POST | none | called by embed.js, open CORS (renamed from `/api/track`) |
| `/api/honeypot` | POST | none | called by embed.js, open CORS |
| Socket.IO `join` | event | JWT in payload | joins a room per `siteId` |
| Socket.IO `new_event` | event (server→client) | — | pushed on new traffic/detection |

## 6. Deviations from the original docs (flagged, not silent)

1. **Email verification was removed from FYP1 entirely (2026-07-21, explicit
   request).** `/api/auth/signup` now returns a usable session immediately
   and accounts are auto-verified — no code, no email step at all.
   **This directly contradicts PRD.md's "Must-have" wording and its literal
   success criteria** ("unverified users cannot log in") — if your report
   or viva claims this feature exists, say plainly that it was descoped,
   don't gloss over it. For context/history: it was originally built
   OTP-code based (`/api/auth/verify-otp`, `/api/auth/resend-otp`,
   6-digit code, matching the already-built frontend's `VerifyOtp.jsx`
   rather than PRD.md's link-based description), then removed entirely
   per a later explicit request. See Memory.md for the full timeline.
2. **Real-time dashboard updates use Socket.IO, not polling.** The frontend's
   `useLiveTraffic.js` hardcodes `socket.io-client` with a *direct* WebSocket
   connection (no polling handshake first). Implemented with Flask-SocketIO
   running in **eventlet** mode (pure Python — no Node introduced, per
   Rules.md #2). Threading mode was tried first and doesn't reliably support
   a direct WebSocket connection on Windows/Werkzeug's dev server — see
   known limitations below.
3. **Tracker + honeypot are one combined script** (`/embed.js`), not two
   separate files, because the frontend's `InstallSnippet` UI only shows
   one snippet to paste (matches the "one line of JS" pitch in the proposal).
4. **Script/route naming avoids "tracker"/"track".** Originally
   `/tracker.js` + `/api/track`, renamed to `/embed.js` + `/api/event`
   after real-world testing showed ad-blockers and browser tracking
   protection (uBlock Origin, Brave Shields, Safari ITP, Firefox ETP)
   silently block requests matching those filename/path patterns —
   invisible to both the visitor and the server logs. Worth a line in the
   report: this is a genuine, known limitation of client-side tracking in
   general, not specific to this implementation.
5. **Database is Postgres, not MySQL (2026-08-01, explicit request).**
   PRD.md/Rules.md both specify MySQL. Switched because Render (the chosen
   free deployment host) has no free managed MySQL — only Postgres. This is
   a genuine deviation from the original requirements, not a compatible
   substitution — **say so plainly in your report/viva rather than
   describing the system as MySQL-based.** The switch itself was low-risk:
   the codebase used only standard SQLAlchemy ORM types and zero raw
   SQL/MySQL-specific syntax, so `PyMySQL` was swapped for `psycopg2-binary`
   and the connection string scheme changed — verified by installing a real
   Postgres server and running the full signup → tracking → honeypot →
   auto-block → dashboard flow against it end-to-end (not just the test
   suite), all passing identically to the MySQL version.

## 7. Known limitations / tech debt for the FYP1 report

- `db.create_all()` is used instead of Alembic migrations — fine for FYP1's
  single-environment scope, would need migrations before a real production
  deploy.
- The "suspicious" traffic label uses placeholder rule-based thresholds
  (`app/services/scoring.py`) — flagged inline as needing your review before
  going in the report; not an ML model (that's FYP2, correctly out of scope here).
- `budgetSavedUsd` is a rough estimate (`bots × assumed CPC`), not a
  validated figure — labeled as such in the code.
- Socket.IO runs via **eventlet** (`app/extensions.py`, `async_mode="eventlet"`)
  rather than Flask's plain dev server — eventlet is the mode Flask-SocketIO's
  own docs recommend, and it's what correctly supports the frontend's direct
  WebSocket connection. `eventlet.monkey_patch()` must run as the very first
  line of `run.py`, before any other imports — don't reorder it. Eventlet
  itself is in "bugfix only" maintenance mode upstream; fine for an FYP, but
  worth a one-line mention in the report as a known dependency risk.
- The dev server's auto-reloader is disabled (`use_reloader=False`) because
  it conflicts with eventlet's monkey-patching — restart manually after code
  changes.

## 8. Deploying — Render (backend) + Vercel (frontend)

**Database is now Postgres, not MySQL** — see section 6 below for why this
changed and how to flag it in your report.

Render needs a `Procfile` in the repo root:
```
web: gunicorn -k eventlet -w 1 run:app --bind 0.0.0.0:$PORT
```

Render setup:
1. Push this repo to GitHub
2. render.com → New → Web Service → connect the repo (free tier, no card)
3. Add a **PostgreSQL** database (Render → New → PostgreSQL, free tier)
4. Copy its **Internal Database URL** into this service's `DATABASE_URL`
   environment variable — reformat it from Render's `postgres://...` to
   `postgresql+psycopg2://...` (SQLAlchemy needs the explicit driver name)
5. Set the rest of the environment variables from `.env.example`
   (`SECRET_KEY`, `JWT_SECRET_KEY`, `FRONTEND_ORIGIN`, etc.) in Render's
   dashboard
6. Deploy — Render gives you a permanent `*.onrender.com` URL

Note: Render's free tier spins down after 15 minutes of no traffic (30-60s
cold start on the next request) — fine for FYP demo purposes, worth knowing
if you're demoing live and it's gone quiet beforehand.

(`-w 1`: Socket.IO's in-memory room state doesn't share across multiple
worker processes without a message queue like Redis — out of scope for FYP1.)
