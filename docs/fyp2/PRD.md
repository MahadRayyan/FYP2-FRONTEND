# PRD.md — AdShield AI, FYP2

## Context

FYP1 delivered a complete, deployed, rule-based fraud detection system: a
honeypot trap (100% confidence against non-rendering scraper bots), simple
heuristic thresholds for "suspicious" traffic, a live dashboard, and manual/
automatic IP blocking. It is deployed and working (Render + Vercel +
PostgreSQL) and has been verified against real, uncontrolled traffic on a
live e-commerce site.

FYP1's own documentation states its central limitation plainly: **the
honeypot cannot catch a bot sophisticated enough to render the page like a
real browser** (headless-browser automation, AI agents that visually or
structurally interpret the page). Closing that gap — without simply raising
false-positive risk — is the entire reason FYP2 exists.

## Purpose

Build a behavioral machine-learning classifier, trained on real store
traffic, that can flag likely-fraudulent visitors even when they don't fall
into the honeypot's trap — and integrate detection results directly with
the ad platforms store owners are actually paying (starting with Google
Ads), so protection becomes automatic rather than something the store owner
has to act on manually.

## Objectives

1. Collect real, consenting store-owner traffic data to train against —
   not synthetic/simulated data (see Data_Collection_Plan.md).
2. Establish a defensible labeling methodology given that no single data
   source hands us a proven "this is fraud" label except the FYP1 honeypot
   itself (see Design.md §2, weak supervision).
3. Train and evaluate a classifier that outperforms the FYP1 rule-based
   heuristic on held-out, honeypot-confirmed bot examples.
4. Integrate with the **Google Ads API and the Meta (Facebook) Marketing
   API** for automatic IP exclusion, so a confirmed-fraud IP stops being
   billed for directly at the ad-platform level, not just stops being
   counted in AdShield's own dashboard (closing the scope gap FYP1
   explicitly flagged: AdShield cannot block a visitor from the store's
   own site, only from being processed as legitimate traffic). Both ad
   platforms are in scope, not Google alone, since store owners
   realistically run campaigns on both.
5. Add device/browser fingerprinting to improve visitor-counting accuracy
   beyond IP address (FYP1 known limitation: shared-WiFi visitors undercount).
6. **Security hardening of the FYP1 tracking/ingestion pipeline** — raised
   directly by the FYP1 evaluator and deliberately deferred rather than
   patched piecemeal (see Memory.md and Rules.md #10, Design.md §7). This
   covers, at minimum: closing the `X-Forwarded-For` IP-spoofing gap in
   `get_client_ip()`, moving away from a plaintext, trivially-visible
   `site_id` as the sole trust anchor for the public tracking endpoints,
   and a general security review of the deployed system (rate limiting,
   input validation, secrets handling, transport security).

## Explicit non-goals for FYP2

- Replacing the FYP1 honeypot or rule-based heuristics — the ML classifier
  is an additional detection layer, not a replacement. The honeypot remains
  the system's only 100%-confidence signal and should keep functioning
  exactly as-is.
- Guaranteeing detection of every possible sophisticated bot. No fraud
  detection system — commercial or academic — claims certainty against a
  motivated, resourced adversary (see FYP1 conversation record on this
  point). The realistic goal is raising the cost/difficulty of evasion and
  catching the overwhelming majority of real-world fraud, not achieving
  provable completeness.
- A from-scratch deep-learning system. Given FYP timescales and the size of
  realistically obtainable training data, start with a well-understood,
  classical ML approach (e.g. gradient-boosted trees) before considering
  anything heavier — see Design.md §3.

## Success Criteria

- A working labeled dataset exists, built from at least one full outreach
  cycle (see Data_Collection_Plan.md), with labels traceable to their
  source (honeypot-confirmed vs. heuristic-inferred).
- A trained classifier exists, with evaluation reported specifically
  against honeypot-confirmed bot examples (the only ground-truth labels
  available — see Design.md §2 for why this matters more than reporting
  accuracy against the full, weakly-labeled set).
- The classifier is integrated into the live AdShield backend as an
  additional signal on the dashboard (e.g. a confidence score per session),
  without breaking or replacing any FYP1 functionality.
- Google Ads API integration successfully excludes at least one
  honeypot-confirmed fraud IP from a real connected Ads account in a live
  test.
- Meta Marketing API integration successfully excludes at least one
  honeypot-confirmed fraud IP from a real connected Meta/Facebook Ads
  account in a live test.
- The `X-Forwarded-For` IP-spoofing gap identified during FYP1 evaluation
  is closed, with a real, simulated-attack test proving it (not just a
  code review) — same verification standard FYP1 held itself to throughout.
- The public tracking endpoints (`/api/event`, `/api/honeypot`) no longer
  rely on a plaintext, easily-copyable `site_id` alone as their only trust
  anchor — see Design.md §7 for the specific mechanism chosen.
- Every deviation from this PRD, made during FYP2 development, is logged in
  Memory.md and flagged here or in the final report — same standard FYP1
  held itself to.

## Team & Supervision

Unchanged from FYP1: Syed Mahad Ur Rayyan (Team Lead), Hazeez Ur Rehman,
Areeb Zia, Sami Uddin. Supervised by Sir Mukesh Kumar Rathi. University of
Karachi, Department of Computer Science.
