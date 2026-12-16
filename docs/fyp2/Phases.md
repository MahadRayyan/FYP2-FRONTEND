# Phases.md — AdShield AI, FYP2

Each phase below defines what "done" looks like. Check phases off in
Memory.md's progress tracker as they're completed — don't mark a phase done
until its own criteria are actually met, not just attempted.

> **Status update 2026-12-15 (FYP2 build).** Boxes below are ticked only where
> the item's own wording is met. Items done in a different way than written
> (for example on synthetic data, or in a sandbox instead of a live account)
> are left unticked with a "Status" note, so nothing is over-claimed
> (Rules.md #1, #4). Details: Memory.md and the FYP2 report.

## Phase 0 — Outreach & Consent (in progress as of FYP1 completion)

- [ ] Data-request presentation (already built during FYP1 — see project
      history) sent to at least 5 candidate store owners.
- [ ] At least 2–3 store owners have agreed to participate, via either:
      Option A (install the FYP1 tracking script for a trial period), or
      Option B (share existing GA4/Clarity/Ads exports).
- [ ] Access/exports actually received and stored securely (not just
      promised).

**Done when:** at least one real, non-trivial dataset (beyond AdShield's
own limited internal test data) is in hand.

**Status: not done.** No store data was received. Deviation (logged in
Memory.md): a 1,000,000-session synthetic dataset was generated instead so
Phases 2–7 could proceed. Every result built on it is labelled synthetic.

## Phase 1 — Data Collection Infrastructure

- [ ] If any store owner chooses Option A: confirm their FYP1 tracking
      script is correctly installed and generating data (same verification
      steps used during FYP1 — check for `POST /api/event` in logs).
- [ ] For Option B contributors: confirm exports requested cover the
      specific dimensions needed for labeling (see
      Data_Collection_Plan.md — GA4 needs Session source/medium + Device +
      Country + Date together, not a single-dimension aggregate report,
      which was a real mistake caught and corrected during FYP1's own
      exploratory data pull).
- [ ] BigQuery linking requested from any Option-B store owner still
      willing to set it up, even retroactively — it only accumulates data
      from the point it's turned on, so earlier requests are strictly
      better than later ones.

**Done when:** raw data (from all participating sources) is collected and
stored in one place, in its original/raw form, before any cleaning.

**Status: not done (no participants).** The infrastructure is ready: the
FYP2 tracker now also sends a behaviour summary (scroll, pointer, click
timing, device fingerprint) stored in `session_behavior`, so any store that
installs the snippet generates every model feature automatically.

## Phase 2 — Labeling

- [x] Apply the weak-supervision scoring rubric (Design.md §2) to every
      session in the raw dataset, producing a label: `bot` (only from FYP1
      honeypot-confirmed detections), `suspicious`, or `legit`.
- [ ] Manually spot-check a sample (suggest: 50–100 sessions) of the
      `suspicious`/inferred-`bot` labels by hand. Do they look believable
      on manual review? Document the spot-check result — this is citable
      methodology, not busywork (see Design.md §2).
- [x] Produce a single, versioned labeled dataset file (e.g. CSV/Parquet)
      that the training phase reads from — don't train directly against
      scattered raw exports.

**Done when:** a labeled dataset exists, is spot-checked, and its labeling
methodology is written up (this becomes part of the FYP2 report's
Methodology section almost verbatim).

**Status: partly done.** The labeled dataset is synthetic
(`adshield_synthetic_sessions_balanced_1000k_seed20261215.parquet`, SHA-256
recorded in `backend/ml/results/metrics.json`), labelled by the Design.md §2
rubric, methodology written in the report. The manual spot-check needs a
person: the 100-session sample is ready in
`docs/labeling/spot_check_sample_100.csv`.

## Phase 3 — Model Training & Evaluation

- [x] Split the labeled dataset into train/test sets. Critically:
      **evaluate primarily against the honeypot-confirmed `bot` subset**,
      since that's the only label in the dataset that isn't itself an
      estimate (see Design.md §2 and PRD.md Success Criteria).
- [x] Train a baseline classical ML model first (see Design.md §3) before
      considering anything more complex.
- [x] Record precision/recall/F1 (not just accuracy — a fraud dataset is
      almost certainly imbalanced, and accuracy alone is misleading on
      imbalanced data).
- [x] Compare the trained model's performance against the FYP1 rule-based
      heuristic's performance on the same evaluation set, to demonstrate
      the ML layer is actually adding value, not just adding complexity.

**Done when:** a trained model exists with documented evaluation metrics,
and a clear, honest statement of whether/how much it outperforms the FYP1
heuristic baseline.

**Status: done on synthetic data.** Time split (train Jun–Sep, validate Oct,
test Nov 2026) plus a held-out-store check. On the test month XGBoost flags
91.8% of honeypot-confirmed bots vs 43.9% for the FYP1 heuristic, and wrongly
flags 6.8% of legit sessions vs 18.6%. Full numbers: report §Results and
`backend/ml/results/metrics.json`. Training is reproducible (fixed seed,
pinned versions, two identical runs recorded in
`docs/evidence/reproducibility.txt`).

## Phase 4 — Backend Integration

- [x] Add the trained model (or a served version of it) as a new signal in
      the existing Flask backend — additive, not replacing the honeypot or
      heuristic logic already in production.
- [x] Expose the model's confidence/verdict on the dashboard (e.g. an
      additional "ML risk score" alongside the existing legit/suspicious/
      bot labels) — don't silently replace the existing three-way label
      without discussing that scope change first, per the same
      no-silent-deviation discipline FYP1 held to throughout.
- [x] Verify end-to-end against a real request, not just a unit test —
      same standard FYP1 held itself to at every stage (curl/real traffic
      testing, not just assuming code correctness).

**Done when:** the model is live in the deployed backend and its output is
visible on the real, deployed dashboard.

**Status: built and verified locally, not yet deployed.** Real HTTP requests
against gunicorn score sessions and the dashboard shows the ML risk badge,
an "ML high risk" card and an ML risk panel. Deploying to Render/Vercel is
the owner's step (`docs/DEPLOY.md`).

## Phase 5 — Ad Platform Integration (Google Ads + Meta)

- [ ] Register for Google Ads API access (requires a real, connected Ads
      account from a participating store owner — this is a real
      prerequisite, not optional).
- [ ] Register for Meta (Facebook) Marketing API access, similarly
      requiring a real, connected Meta Ads account from a participating
      store owner.
- [x] Build the integration that takes a honeypot-confirmed (not merely
      ML-flagged) fraud IP and submits it as an IP exclusion via each
      platform's API.
- [ ] Test against one real, live, connected account on each platform, and
      confirm the exclusion actually appears in that platform's own
      settings UI — not just a "200 OK" from the API.

**Done when:** at least one real IP exclusion has been successfully pushed
to a real Google Ads account **and** a real Meta Ads account, each
independently confirmed (e.g. a screenshot of it appearing in that
platform's UI).

**Status: integration built, not yet proven on real accounts.** Only
honeypot-confirmed detections trigger it (tested). Google Ads: negative
`ipBlock` campaign criterion via the REST API. Meta: deviation, Meta has no
IP exclusion, so confirmed bots are sent as a Conversions API event and
excluded through a Website Custom Audience. Runs in mock mode by default;
sandbox mode uses a Google Ads test account and Meta test events. Registering
the developer token / Meta app and the screenshot evidence need the team
(`docs/DEPLOY.md` §4–5). The third box (build the integration) is ticked.

## Phase 6 — Security Hardening

Raised directly by the FYP1 evaluator; deliberately scoped here rather than
patched piecemeal during FYP1. See Design.md §7 for full technical detail
on each item.

- [x] Fix the `X-Forwarded-For` IP-spoofing gap in `get_client_ip()` —
      trust only the proxy-appended hop, not client-supplied values.
      Verify with a real simulated spoofing attempt (forge a header,
      confirm the forged IP is *not* what gets blocked), not just a code
      review.
- [x] Replace or supplement the plaintext `site_id` as the sole trust
      anchor for `/api/event` and `/api/honeypot` — these endpoints must
      stay callable from any visitor's browser on any customer's site
      (an unavoidable constraint, same as any tracking pixel), but the
      current design lets anyone who views a customer's page source send
      arbitrary fake events under that site's identity indefinitely. See
      Design.md §7.2 for candidate approaches (signed/HMAC tokens,
      rate limiting, anomaly detection on the ingestion endpoints).
- [x] Add rate limiting to the public ingestion endpoints, so a single
      source can't flood a customer's account with fake events even
      before the trust-anchor fix above is fully in place.
- [x] General review: transport security (confirm HTTPS is enforced
      everywhere, not just assumed via Render's default), secrets
      handling (confirm no credentials leaked into logs or client-visible
      responses), dependency vulnerability scan on `requirements.txt`.
- [x] Document every change here as a real fix, verified the same way
      FYP1 verified its own fixes throughout development — a real,
      reproduced attack/exploit attempt before and after, not just "should
      be fixed now."

**Done when:** the spoofing gap is closed and verified with a real attack
simulation, a documented decision exists for the `site_id` trust-anchor
problem (even if full implementation is partial), and rate limiting is in
place on both public ingestion endpoints.

**Status: done.** Evidence in `docs/evidence/` and `docs/SECURITY.md`:
before/after spoofing run against a real server (FYP1 blocked the victim,
FYP2 blocks the attacker), signed ingestion tokens (soft mode by default,
enforce after rollout), rate limits per IP and per site (429 after 10
honeypot posts/min), HTTPS redirect + HSTS, production secret checks,
dependency scan 20 → 0 advisories (backend) and 9 → 0 (frontend).

## Phase 7 — Report & Evaluation Prep

- [x] Write up Methodology (labeling approach), Results (model metrics vs.
      baseline), and Limitations sections, matching the honesty standard
      set by FYP1's own documentation (Section 9 "Deviations" and Section
      10 "Known Limitations" in the FYP1 report).
- [x] Write up the Security Hardening work (Phase 6) as its own section —
      what the evaluator flagged, what was found, what was fixed, and how
      each fix was verified. This is a strong section to have, not one to
      downplay: it demonstrates the team responds to real feedback rather
      than ignoring it.
- [x] Explicitly restate what FYP2 does and does not solve — e.g. does the
      ML model catch every sophisticated bot? (Almost certainly not —
      state this plainly, as FYP1 did for the honeypot's own limits.)

**Done when:** documentation exists that could stand up to the same kind of
scrutiny FYP1's did.

**Status: draft done.** `docs/AdShield_FYP2_Report.docx`. Still to add by
the team: the manual label spot-check result, deployment screenshots and the
Phase 5 platform screenshots once they exist.
