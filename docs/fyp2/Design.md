# Design.md — AdShield AI, FYP2

## 1. System Design Overview

FYP2 adds one new component to the existing FYP1 architecture: a trained
classifier that consumes session-level features and outputs a fraud-risk
signal, integrated into the existing Flask backend as an additional field
alongside the current `legit` / `suspicious` / `bot` label. It does not
replace any FYP1 component. See Phases.md Phase 4 for integration details.

Google Ads and Meta Marketing API integration (Phase 5) is a separate,
additive component: a small service that, on a honeypot-confirmed
detection, calls each connected ad platform's API to submit that IP as an
exclusion on the store owner's account there.

Security hardening (Phase 6) touches the existing FYP1 ingestion endpoints
(`/api/event`, `/api/honeypot`) directly — see §7 for the specific gap
found and the fix design.

## 2. Labeling Methodology — Weak Supervision

### 2.1 The core problem

No single available data source hands us a proven "this was fraud" label
for every visitor. FYP1's honeypot is the only mechanism that produces a
label with genuine certainty (no human can trigger it, by construction).
Everything else — GA4, Microsoft Clarity, Google Ads reports, server logs —
gives us *signals*, not verdicts.

### 2.2 The approach: weak supervision

This is a standard, citable technique for exactly this situation: combine
several imperfect signals into a working label, while being explicit that
the result is inferred, not proven. Concretely:

**Ground truth label (`bot`):** any session tied to an FYP1
honeypot-confirmed detection (`honeypot_detections` table). This label is
never inferred, always drawn directly from FYP1's existing, already-tested
detection pipeline.

**Inferred labels (`suspicious` / `legit`):** derived from a scoring rubric
applied to sessions from GA4/Clarity/Ads/server-log data. Each session
accumulates flags:

| Signal | Source | Flags as |
|---|---|---|
| Session duration under ~2 seconds | GA4 | suspicious |
| Zero scroll depth on a long page | Clarity | suspicious |
| High rage-click / dead-click % | Clarity | suspicious |
| IP from a known datacenter/cloud range (AWS, GCP, Azure) | IP lookup | suspicious → probable bot if combined |
| Many sessions from the same IP in a short window | GA4 / server logs | suspicious → probable bot if combined |
| JavaScript errors flagged | Clarity | suspicious |
| Anomalous/irrelevant search term or placement (paid traffic only) | Google Ads reports | suspicious |
| No other flags, normal scroll/duration | — | legit |

**Threshold rule:** 0 flags → `legit`; 1–2 flags → `suspicious`; 3+ flags,
or one "hard" signal (e.g. a confirmed datacenter IP burst) → `probable
bot`. Note: `probable bot` (inferred) is a distinct category from `bot`
(honeypot-confirmed) — never merge these two in the dataset schema or in
reporting. See Rules.md #3.

### 2.3 Validating the inferred labels

Per Phases.md Phase 2: manually spot-check a sample (50–100 sessions) of
inferred `suspicious`/`probable bot` labels against human judgment before
trusting them for training. Record this spot-check explicitly — it's real
methodology, not a formality, and materially strengthens the FYP2 report's
credibility.

### 2.4 Evaluation discipline

Train on the full weakly-labeled dataset (honeypot-confirmed + inferred).
**Evaluate primarily against the honeypot-confirmed subset** — the only
labels defensible as ground truth without caveats. Reporting accuracy
against the full weakly-labeled set alone risks circularity (the model
partially learning to reproduce the same heuristic that generated its own
labels) and overstates confidence. See Rules.md #7.

## 3. Model Architecture

### 3.1 Recommended starting point

A classical, tree-based classifier — e.g. **gradient-boosted trees**
(XGBoost or LightGBM) or, as an even simpler baseline, **logistic
regression** on engineered features. Rationale:

- Realistic FYP-scale labeled datasets (hundreds to low thousands of
  sessions, not millions) do not favor deep learning, which typically needs
  much larger data to outperform classical methods.
- Tree-based models handle mixed feature types (categorical + numerical)
  well without heavy preprocessing.
- Feature importances are directly interpretable — useful both for
  debugging the model and for explaining results in the report/viva,
  unlike a black-box deep network.

### 3.2 Candidate features (session-level)

- Session duration
- Pages viewed per session
- Click count, click timing distribution
- Scroll depth (if available from Clarity)
- Time-of-day, day-of-week
- Device category, browser, OS
- Country / geolocation
- IP type (residential vs. datacenter range, via IP lookup)
- Referrer/traffic source
- Whether the honeypot trap was present on the visited page (control
  variable, not a leak — the model should not see honeypot outcome as an
  input feature for sessions being predicted, only for sessions used to
  derive the ground-truth label itself)

### 3.3 What NOT to do

- Do not include the honeypot outcome as an input feature to the model —
  it's the label source for ground-truth rows, not a feature; including it
  would make the model trivially "predict" bot status by checking whether
  it was already caught, which defeats the purpose (the model needs to
  generalize to visitors who never triggered the honeypot at all).
- Do not deep-learn from scratch without first establishing the classical
  baseline's performance — see Rules.md #6.

## 4. Data Schema (Labeled Training Set)

One row per session, minimum fields:

| Field | Type | Notes |
|---|---|---|
| session_id | string | internal identifier |
| store_id | string | which participating store this came from |
| label | enum | `bot` (honeypot-confirmed) / `probable_bot` (inferred) / `suspicious` / `legit` |
| label_source | enum | `honeypot` / `heuristic` — never blur these (Rules.md #3) |
| [feature columns] | various | per §3.2 |
| collected_at | datetime | |

## 5. Ad Platform Integration Design (Google Ads + Meta)

- Trigger: only a honeypot-confirmed detection (Rules.md #4 — no
  overclaiming from ML-inferred signals alone) initiates an exclusion call,
  on both platforms.
- Flow: FYP1 honeypot detection → Flask backend → ad-platform API client
  (Google Ads API client, and separately the Meta Marketing API client) →
  submit IP exclusion on the connected store owner's account on that
  platform → log the API response for auditability (mirroring FYP1's
  honeypot_logs/honeypot_detections separation pattern — always log the
  attempt, regardless of outcome).
- Store owners must explicitly connect each ad account they want covered
  (OAuth per platform) — never assume access; this is a new consent point
  beyond the original data-sharing consent from Phase 0, and is separate
  per platform (a store owner may connect Google Ads only, Meta only, or
  both).
- The two platforms have different APIs, auth flows, and exclusion
  mechanisms — do not assume the Google Ads integration code can be
  trivially reused for Meta; budget separate implementation and testing
  time for each (see Phases.md Phase 5).

## 6. Known Design Risks (acknowledge now, don't discover late)

- Realistically small labeled dataset size may limit model performance —
  state this honestly in the final report rather than overstating results.
- Weak-supervision labels carry inherent noise; the spot-check (§2.3)
  mitigates but does not eliminate this.
- Google Ads and Meta Marketing API access/quotas and store-owner OAuth
  consent are external dependencies outside the team's control, for each
  platform independently — build in time buffer for this in Phases.md
  Phase 5.

## 7. Security Hardening

Raised directly by the FYP1 evaluator: if someone obtains the tracking
script's URL or a customer's `site_id`, what can they actually do? This
section documents the real answer and the design for closing the gap,
rather than leaving it as an unresolved concern.

### 7.1 What is and isn't actually exposed

- **Cannot be done** with just the script URL or a `site_id`: read any
  store owner's dashboard data. Every read endpoint
  (`/api/dashboard/summary`, `/events`, `/blocklist`, `/script`) requires
  a JWT tied to that store owner's own login — `site_id` alone grants no
  read access whatsoever.
- **Can be done** with just a `site_id` (visible in any customer's page
  source, unavoidably — same as any tracking pixel ID industry-wide):
  submit fake `/api/event` or `/api/honeypot` requests under that
  customer's identity. This is a data-pollution / abuse risk, not a
  data-theft risk.
- **The specific, confirmed vulnerability** (found and verified during the
  FYP1→FYP2 transition, then deliberately reverted rather than patched
  piecemeal — see Rules.md #9): `get_client_ip()` trusts the *first*
  `X-Forwarded-For` value, which is attacker-controlled. Combined with a
  known `site_id`, this lets an attacker forge a fake honeypot hit
  claiming to be an arbitrary IP, causing that (possibly entirely
  innocent) IP to be auto-blocked in the customer's account.

### 7.2 The fix: trust only the proxy-appended hop

The app sits behind exactly one trusted reverse proxy in deployment
(Render's edge). A proxy *appends* to `X-Forwarded-For`, it doesn't
replace it — so the *last* entry is the one the trusted proxy itself
observed, while earlier entries (including the first) may be
client-supplied and unverified. Fix: read the last hop, not the first.
This was implemented and verified with a real simulated spoofing attempt
during the FYP1→FYP2 transition (forged first-hop IP correctly ignored,
real proxy-verified IP correctly attributed) before being reverted per
team decision to scope it as FYP2 work — the verified fix can be
reapplied directly in Phase 6 rather than re-derived from scratch.

Caveat to carry into FYP2: this assumes exactly one trusted proxy hop. If
a CDN or additional proxy layer is ever added in front of Render, this
logic needs revisiting.

### 7.3 Beyond the spoofing fix: site_id is a public identifier, not a secret

Fixing the spoofing bug closes one specific abuse path, but doesn't change
the fact that `site_id` itself is, and will remain, visible to anyone
(Rules.md #10) — this is inherent to how client-side tracking scripts
work, not a defect. Candidate approaches to reduce the impact of that
(pick and document one, don't leave this undecided):

- **Rate limiting** per `site_id` on `/api/event` and `/api/honeypot` —
  simplest, catches high-volume abuse regardless of the trust-anchor
  question, and is worth doing regardless of which other approach is
  chosen.
- **Signed/HMAC request tokens** — the tracking script, rather than
  sending a raw `site_id`, sends a token derived from `site_id` plus a
  timestamp and an HMAC signature computed with a server-side secret
  embedded at script-generation time. This doesn't hide `site_id` (still
  visible in the script tag) but makes forged requests harder to construct
  without knowing the secret, and enables replay-window limits (reject
  timestamps too far in the past).
- **Anomaly detection on the ingestion endpoints themselves** — flag (not
  necessarily block) unusual patterns for a given `site_id`: implausible
  event volume, geographically impossible session bursts, etc.

Recommendation for FYP2: implement rate limiting first (Phase 6, low
effort, immediate value), then evaluate whether HMAC signing is worth the
added complexity given the realistic threat model for an FYP-scale
deployment — document that decision either way, don't leave it silent.

### 7.4 What this section is NOT claiming

Per Rules.md #4: this hardening reduces abuse risk, it does not make the
public ingestion endpoints "unhackable." Any endpoint that must remain
callable from an arbitrary visitor's browser on an arbitrary customer's
site — a hard requirement of how tracking scripts work at all — cannot be
made as strongly protected as an authenticated endpoint. State this
plainly in the FYP2 report rather than overclaiming.
