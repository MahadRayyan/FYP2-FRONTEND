# AdShield AI — FYP2

Click-fraud detection for small online stores. FYP2 builds on the deployed
FYP1 system (honeypot trap, heuristic labels, live dashboard, IP blocking) and
adds, without removing any FYP1 behaviour:

| Area | What FYP2 adds | Where |
|---|---|---|
| ML risk score | XGBoost session classifier (logistic-regression and FYP1-heuristic baselines), served as an extra score next to FYP1's labels | `backend/ml/`, `backend/app/ml/` |
| Ad platforms | Google Ads IP exclusion and Meta audience exclusion, triggered **only** by honeypot-confirmed bots, OAuth per store, audit log; mock/sandbox/live modes | `backend/app/ad_platforms/` |
| Security hardening | X-Forwarded-For spoofing fix, rate limits, signed ingestion tokens, security headers, HTTPS, secret checks, dependency upgrades | `docs/SECURITY.md` |
| Zero-cost add-ons | WhatsApp/Telegram attack alerts and weekly PDF report through self-hosted n8n, live attack map (GeoLite2 + Leaflet/OSM), FingerprintJS device ids | `integrations/n8n/`, dashboard |
| Fixes | iOS devices were reported as macOS (`ua_parser.py`); dashboard `limit` parameter could crash | backend |

**Data honesty:** no real store data was available, so the model was trained
and evaluated on a 1,000,000-session **synthetic** dataset. Its numbers show
the pipeline works on the simulated threat model; they are not a measurement
on real traffic. See `backend/ml/README.md`.

## Layout

```
backend/        Flask API (FYP1 + FYP2), tests, ML training (ml/), saved model (app/ml/artifacts/)
frontend/       React dashboard (FYP1 + FYP2 panels)
integrations/   n8n workflows (alerts, weekly report) + docker-compose
docs/           SECURITY.md, DEPLOY.md, evidence/, fyp2/ (Memory.md, Phases.md), report
render.yaml     optional Render Blueprint
```

## Run locally

Backend (Python 3.13):

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # set DATABASE_URL (Postgres) or use sqlite:///dev.db for a quick try
python run.py                 # http://localhost:5000
```

Frontend (Node 20+):

```bash
cd frontend
npm install
cp .env.example .env          # VITE_API_BASE_URL=http://localhost:5000
npm run dev                   # http://localhost:5173
```

Sign up, copy the tracking snippet from **Script**, paste it into any test
page, and browse it: sessions appear live with an ML risk badge. The FYP1 demo
bot script still triggers the honeypot, which now also writes an ad-platform
audit entry (mock mode) and can send an alert.

## Tests

```bash
cd backend
pip install -r requirements-ml.txt
python -m pytest -q
```

## Model

The app loads the saved model in `backend/app/ml/artifacts/` and never
trains at start-up, so results are identical every time it runs. To
reproduce the training and every number in the report:
`python -m ml.train --data <dataset.parquet>` (see `backend/ml/README.md`).

## Deploy

Render (backend + Postgres) and Vercel (frontend), as in FYP1. Step-by-step,
including Google Ads/Meta test accounts, MaxMind and n8n: `docs/DEPLOY.md`.
**First check the FYP1 secrets** (`docs/DEPLOY.md` §0).
