# Memory.md — AdShield AI, FYP2
## Progress Log

**Purpose:** Updated as you go, not written upfront. Paste this file's
content at the start of every new session (with Claude or otherwise) so
there's context without re-explaining from scratch. Keep entries short and
factual.

**How to update it:** At the end of each work session, ask for an update
with what was done. Keep the newest entry at the top of the Session Log.

---

## Current Status

- **Current phase:** Phase 7 — Report & Evaluation Prep (draft written);
  deployment and real-account steps are with the team.
- **Last completed phase:** Phase 6 — Security Hardening. Phases 3 and 4
  are done on synthetic data / locally (see Phases.md status notes).
- **Blocked on:** (1) real store data (Phase 0 never produced any, so the
  model is trained on synthetic data); (2) Google Ads developer token + test
  account and a Meta app for Phase 5 evidence; (3) deploying the FYP2 build
  and rotating the secrets leaked in the FYP1 archive (docs/DEPLOY.md §0);
  (4) the manual 100-session label spot-check (docs/labeling/).

## What's Built So Far (FYP2)

- [ ] Phase 0 — Outreach & Consent
- [ ] Phase 1 — Data Collection Infrastructure
- [ ] Phase 2 — Labeling (synthetic dataset labelled; manual spot-check pending)
- [x] Phase 3 — Model Training & Evaluation (on synthetic data)
- [ ] Phase 4 — Backend Integration (built + verified locally; not yet deployed)
- [ ] Phase 5 — Ad Platform Integration (built, mock/sandbox; real-account proof pending)
- [x] Phase 6 — Security Hardening
- [ ] Phase 7 — Report & Evaluation Prep (draft report written)

(Check these off in Phases.md's own per-phase checklists as work is done —
this table is just a quick-glance summary.)

## What FYP2 Inherits from FYP1 (already done, don't redo)

- A fully working, deployed backend (Flask, PostgreSQL, Render) and
  frontend (React, Vercel) — see the FYP1 project's own README.md and
  Memory.md for full history, including every deployment issue
  encountered and resolved (Cloudflare Tunnel instability, MySQL→Postgres
  switch, Render start-command/eventlet configuration, Vercel SPA routing).
- A working honeypot with strict LOGGED-vs-DETECTED separation — this is
  FYP2's ground-truth label source (Design.md §2). Do not modify this
  logic without a very good, explicitly discussed reason.
- A working manual + automatic IP-blocking system.
- The FYP2 data-request presentation and outreach messaging, already
  written and ready to send.
- A demo bot script proving the honeypot's detection pipeline end-to-end
  (useful for validating any future changes don't break FYP1 behavior).

## Key Decisions Made

- **(Carried from FYP1, still binding):** MySQL → PostgreSQL, per the
  FYP1 Rules.md/Memory.md decision log — FYP2 continues on PostgreSQL,
  not a reason to revisit unless a specific new constraint emerges.
- **(FYP2, at PRD.md creation):** Ground-truth labels come only from the
  FYP1 honeypot; every other data source produces inferred labels via
  weak supervision (Design.md §2). This is the single most important
  methodological decision of FYP2 — do not casually treat inferred labels
  as equivalent to honeypot-confirmed ones anywhere in the codebase,
  dataset, or report.
- **(FYP2, at PRD.md creation):** Start with classical ML (gradient-boosted
  trees / logistic regression), not deep learning, given realistic
  FYP-scale dataset size (Design.md §3, Rules.md #6).
- **(FYP2, 2026-08-18):** Security hardening scope expanded significantly
  after the FYP1 evaluator raised a specific, valid concern (could someone
  who obtains the tracking script's URL or a customer's `site_id` access
  that customer's data?). Investigated during the transition to FYP2: the
  honest answer is no data can be *read* without the store owner's own
  login, but a real, confirmed vulnerability exists in how the public
  ingestion endpoints resolve client IP (`X-Forwarded-For` spoofing — see
  Design.md §7). A working fix was written and verified with a real
  simulated attack, then **deliberately reverted** rather than patched
  into the already-evaluated FYP1 submission — this is now Phase 6 of
  FYP2 (Security Hardening) instead, alongside a broader decision to also
  integrate Meta's Marketing API (not Google Ads alone), since store
  owners realistically advertise on both platforms.

- **DEVIATION (FYP2, 2026-12-15) — synthetic training data.** Phase 0
  produced no store data. To build and test Phases 2–7, a 1,000,000-session
  synthetic dataset was generated (250k per label, balanced at the team's
  request; reserved IP ranges; `data_origin = "synthetic"` on every row;
  DATASHEET.md describes the generator). The model, its metrics and the
  report are all labelled as synthetic. It must not be described as real or
  collected store data. Retrain on real data when any arrives.
- **DEVIATION (FYP2) — Meta has no IP exclusion.** Meta's Marketing API
  cannot exclude IPs. Confirmed bots are sent as a Conversions API event
  (`AdShieldInvalidTraffic`) and excluded through a Website Custom Audience
  on the chosen ad sets. Google Ads uses a real IP exclusion (negative
  `ipBlock` criterion).
- **DEVIATION (FYP2) — XFF walk instead of "last hop only".** Design.md
  §7.2 says trust only the last hop. Render sits behind Cloudflare, so the
  last hop is a Cloudflare address. The fix walks X-Forwarded-For from the
  right, skipping trusted proxies (private ranges, Cloudflare's published
  ranges, `TRUSTED_PROXY_CIDRS`). Same security property, verified with the
  before/after spoofing test.
- **DECISION (FYP2) — site_id trust anchor.** site_id stays public
  (Rules.md #10). Added HMAC-signed short-lived ingestion tokens bound to
  site + IP, rate limits per IP and per site, and input validation. Token
  mode is `soft` by default (log only) so old snippets keep working; switch
  to `enforce` after a week. Rejected requests are not logged (429/401) —
  accepted trade-off.
- **DECISION (FYP2) — model features.** `honeypot_present` is excluded
  (shortcut in the balanced data), as are labels, rubric flags and the
  simulator's actor type. Training and serving share one feature function.
  The served score is prior-shift corrected to natural class shares, which
  makes "high" conservative. App loads the saved model and never retrains.
- **DECISION (FYP2) — the "85% accuracy" request.** Met honestly on
  honeypot detection (91.8%) and clean-subset accuracy (92.5%), and on
  binary fraud-vs-genuine for held-out stores (85.1%). Not met on 4-class
  weak-label accuracy (73.0%) because the labels' own ceiling is 78.5%
  (diagnostic in metrics.json). No tuning on the test month was done to
  chase the number.
- **SCOPE ADDITION (FYP2, team request) — zero-cost extras:** WhatsApp
  (CallMeBot) / Telegram attack alerts and a weekly PDF report through
  self-hosted n8n; live attack map (MaxMind GeoLite2 + Leaflet/OSM);
  FingerprintJS v3 (MIT) device ids, stored only as a salted hash, used for
  unique-visitor counts and device blocking next to IP blocking.
- **FIX (FYP2) — ua_parser.** iPhone/iPad were reported as macOS and Android
  as Linux (FYP1 checked "Mac OS X"/"Linux" first). Reordered; added device
  category. FYP1 dashboards will show iOS/Android correctly from now on.
- **SECURITY (FYP2) — `.env` committed in FYP1.** The FYP1 `.gitignore`
  was UTF-16, so git ignored it and `.env` (local DB password, placeholder
  secret keys) was committed. Not copied into FYP2; the team should check
  Render's secrets and the repo history (docs/DEPLOY.md §0).

## Known Issues / Tech Debt

- **FIXED in FYP2 Phase 6:** the `X-Forwarded-For` IP-spoofing gap in
  `get_client_ip()` (see Key Decisions and docs/SECURITY.md).
- Device-fingerprint collisions: two real visitors with identical devices
  can share a FingerprintJS id, so device blocking could block an innocent
  visitor. Only honeypot-confirmed devices are blocked, and it can be turned
  off (`DEVICE_BLOCKING=false`).
- Rate limits and Socket.IO rooms are in memory: keep one gunicorn worker,
  or use Redis.
- CallMeBot is an unofficial free service; Telegram is the reliable
  fallback.
- Weak-label metrics are partly circular (the model learns the rubric that
  made the labels); the honeypot-first metrics are the ones to quote.
- (Log new issues here as FYP2 work proceeds, same discipline as FYP1's
  own Memory.md.)

## Session Log

*(Newest entry on top.)*

### 2026-12-15 — Session 3 (FYP2 build)
- Did: Built FYP2 on top of FYP1 without removing FYP1 behaviour
  (additive tables only). Synthetic 1M-session dataset; XGBoost + logistic
  regression vs FYP1 heuristic, honeypot-first evaluation, reproducible
  training (seeded, pinned, two identical runs); ML risk score in backend
  and dashboard; Google Ads + Meta exclusion clients (mock/sandbox/live,
  OAuth, encrypted tokens, audit log, honeypot-only trigger); Phase 6
  security hardening with before/after evidence; dependency upgrades;
  n8n alerts, weekly PDF, attack map, FingerprintJS; docs and report draft.
  102 backend tests pass; frontend builds; npm and pip audits clean.
- Next: deploy (rotate FYP1 secrets first), do the label spot-check,
  register Google Ads/Meta test access and capture Phase 5 screenshots,
  keep trying Phase 0 outreach so the model can be retrained on real data.

### [Date TBD] — Session 2
- Did: Expanded FYP2 scope significantly following FYP1 evaluation
  feedback. Added Phase 6 (Security Hardening) covering the
  `X-Forwarded-For` spoofing gap and the broader `site_id`-as-public-
  identifier problem (Design.md §7). Expanded ad-platform integration
  scope from Google Ads alone to Google Ads + Meta Marketing API
  (Phases.md Phase 5, Rules.md #11). Updated PRD.md objectives/success
  criteria, Rules.md (new rules #9–11), and Design.md accordingly.
  Note: a working fix for the spoofing bug was written and verified in
  the FYP1 codebase during this investigation, then explicitly reverted
  per team decision — it is not currently live, by design, and is now
  tracked as FYP2 Phase 6 work instead.
- Next: Begin Phase 0 outreach (unchanged); when Phase 6 work starts,
  the verified fix approach is already documented in Design.md §7.2 and
  doesn't need to be re-derived from scratch.

### [Date TBD] — Session 1
- Did: Created FYP2 planning documents (PRD.md, Phases.md, Rules.md,
  Design.md, Memory.md, Data_Collection_Plan.md), carrying forward the
  same structure and engineering discipline used for FYP1. No FYP2
  development work has started yet.
- Next: Begin Phase 0 — send the FYP2 data-request presentation to
  candidate store owners; track responses in
  Data_Collection_Plan.md's outreach tracker.

---

## Notes for Future Sessions

- Cross-reference PRD.md, Design.md, Rules.md, Phases.md, and
  Data_Collection_Plan.md as needed — this file only tracks *state*, not
  requirements; don't duplicate those docs here.
- If something in this log conflicts with the other docs (e.g. a decision
  made mid-build that changes the original plan), flag the conflict rather
  than silently picking one — same standard held throughout FYP1.
