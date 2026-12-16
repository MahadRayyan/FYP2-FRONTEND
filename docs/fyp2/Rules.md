# Rules.md — AdShield AI, FYP2

These carry forward the same engineering discipline FYP1 was held to
throughout its build. Paste this alongside PRD.md/Phases.md/Design.md at
the start of any new session (with Claude or otherwise) so decisions stay
consistent.

## 1. Never silently deviate from PRD.md or Phases.md

If a decision during FYP2 contradicts something written in PRD.md, Design.md,
or Phases.md, say so explicitly and log it in Memory.md — the same standard
FYP1 held to for every real deviation (email verification removal, MySQL →
PostgreSQL, script renaming, etc.), all documented plainly in the final FYP1
report rather than glossed over. Do the same here.

## 2. FYP1's existing system is not to be broken

The FYP1 backend, frontend, and database are deployed and working. FYP2 adds
to this system — an ML signal, Google Ads/Meta integrations, security
hardening, additional fingerprinting — it does not get to silently break or
replace working FYP1 functionality (the honeypot, the rule-based heuristic,
the dashboard, IP blocking) without that being a discussed, flagged
decision.

## 3. Labels are not all equally trustworthy — never blur this

Only FYP1 honeypot-confirmed detections are ground truth. Every other label
(from GA4, Clarity, Ads reports, or any heuristic scoring) is an *inferred*
label, not a proven one. Never present inferred labels with the same
confidence as honeypot-confirmed ones — in code comments, in the dataset
schema, in the report, or out loud in the viva. See Design.md §2.

## 4. No claims of completeness

Never claim or imply the FYP2 classifier catches "all" sophisticated bots,
that the Google Ads/Meta integrations make fraud "impossible," or that the
security hardening in Phase 6 makes the public ingestion endpoints
unhackable (see Design.md §7.4 — an endpoint that must stay callable by
any visitor's browser can never be as protected as an authenticated one).
State capabilities and limitations with the same precision FYP1's own
documentation used ("catches unsophisticated, non-rendering bots with high
confidence" — not "catches all bots"). This is a credibility strength in
FYP1's report, not a weakness — keep it that way in FYP2's.

## 5. Data privacy commitments, made to store owners during outreach, are binding

The FYP2 data-request materials (built during FYP1) explicitly promised
store owners: no personal customer data collected, data anonymized before
use, used only for this university research, and that they can withdraw at
any time. Every one of these must actually hold true in how the data is
handled — this isn't just outreach copy, it's a commitment the project is
accountable to.

## 6. Prefer classical ML before deep learning

Given realistic FYP-scale dataset sizes and timeline, default to
well-understood classical approaches (e.g. gradient-boosted trees, logistic
regression on engineered features) before reaching for deep learning. If a
deep-learning approach is genuinely justified later, that's a decision to
make explicitly and document the reasoning for — not a default starting
point. See Design.md §3.

## 7. Evaluate against ground truth, not the full weakly-labeled set

When reporting model performance (for the report, for the viva, anywhere),
default to reporting metrics against the honeypot-confirmed subset first,
and be explicit when a number instead reflects performance against the
full, weakly-labeled dataset. Conflating these two is the single easiest
way to accidentally overstate FYP2's results.

## 8. Keep Memory.md current

Same convention as FYP1: update Memory.md at the end of each real work
session (not just when something breaks) so context isn't lost between
sessions or team members.

## 9. Security findings get verified fixes, not assumed ones

The `X-Forwarded-For` IP-spoofing gap identified during FYP1 evaluation was
deliberately reverted rather than patched piecemeal — it's FYP2 Phase 6
work, not a footnote. When it (and any other security item) is actually
fixed in FYP2: every fix must be verified with a real, reproduced
attack/exploit attempt before-and-after, the same standard FYP1 held every
other feature to (real curl/HTTP tests, not just code review or "this
should work now"). A security fix that hasn't been tested against the
actual attack it claims to close is not done.

## 10. Never treat a visible client-side identifier as a secret

`site_id` is, and will remain, visible to anyone who views a customer's
page source — this is unavoidable for any client-side tracking script,
same as a Google Analytics ID or a Meta Pixel ID. Do not design any FYP2
security fix around the assumption that `site_id` can be hidden. Instead,
treat it the way the industry treats this exact problem: as a public
identifier that must be paired with something else (signing, rate
limiting, anomaly detection) to prevent abuse — never as a secret itself.

## 11. Ad-platform API credentials — both platforms, same care

Once Google Ads and Meta Marketing API integration begins (Phase 5), treat
API keys/tokens/access credentials for **both** platforms with the same
care as any other secret — never commit them to a public GitHub repo (same
`.gitignore` discipline established during FYP1's deployment), never share
them outside the team, and use test/sandbox ad accounts wherever possible
before touching a real participating store owner's live account.
