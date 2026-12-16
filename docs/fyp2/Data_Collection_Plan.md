# Data_Collection_Plan.md — AdShield AI, FYP2

This document consolidates the data-collection strategy worked out during
FYP1's planning conversations into one reference, alongside an outreach
tracker to actually run Phase 0 against.

## 1. What We're Asking Store Owners For

Per the FYP2 data-request presentation already built:

- **Not** money, not customer personal data (names, emails, phone numbers,
  payment info — never requested).
- Traffic/visit patterns, and specifically confirmed-fraud examples caught
  by the honeypot if they choose to install the FYP1 tracking script.
- A short participation window (recommended default: **2 weeks**) if they
  choose the install-script option.

## 2. The Two Ways Store Owners Can Contribute (as pitched)

**Option A — Install the FYP1 tracking script for a trial period.**
Best when the store owner is comfortable pasting one line of code (or has
someone who can). Data flows in automatically; they also get to see their
own live AdShield dashboard for free during the trial, as a genuine,
non-monetary benefit — not an overstated incentive.

**Option B — Share data they already have.**
Best when they'd rather not install anything new. Ask specifically for:

| Source | What to request | Notes |
|---|---|---|
| Google Analytics (GA4) | Session source/medium + Device category + Country + Date, together as one Explore report | A single-dimension aggregate export (source/medium alone) is not granular enough — this was a real mistake caught during FYP1's own first data pull; ask for combined dimensions from the start. |
| Google Analytics → BigQuery | Ask them to link GA4 to BigQuery even if not needed immediately | Only accumulates data from the point it's turned on — ask early regardless of when it'll actually be used. |
| Microsoft Clarity | Insights export: Rage clicks %, Dead clicks %, Quick backs %, Excessive scrolling %, JS errors, flagged bot traffic — broken down by device/browser | More directly useful for fraud signals than GA4 alone. |
| Google Ads — Search Terms report | Full export, not filtered | Only covers paid-traffic visitors, not total site traffic — a scoping limitation to note, not a flaw. |
| Google Ads — Placement report | Full export (Display/Performance Max campaigns) | Same paid-traffic-only scoping note applies. |
| Server access logs (Apache/Nginx raw logs) | Full raw log for the collection window | Best source for catching non-JS-executing bots, since it captures every request regardless of whether GA4's JavaScript tracking ever fired. |
| Facebook/Meta Ads Manager | Campaign-level click/engagement export | Optional, if they run Meta ads. |
| Cloudflare Analytics (if applicable) | Bot traffic breakdown | Cloudflare already does some bot classification — useful cross-check signal. |
| Google Search Console | Links report, Security Issues status | Lower priority — mostly SEO-focused, only two sub-reports are actually relevant to fraud signals; don't lead with this one. |

## 3. Privacy Commitments (binding — see Rules.md #5)

- No personal customer data ever requested or stored.
- Data anonymized before use in training.
- Used only for this university research project — never sold or shared.
- Store owner can withdraw / stop the trial at any time, no explanation
  required.

These are commitments made directly to store owners in the outreach
materials — they must actually be honored in how data is handled
throughout FYP2, not just written as a nice line in a slide deck.

## 4. Outreach Tracker

Update this table as Phase 0 progresses.

| Store / Contact | Option chosen (A/B/undecided) | Status | Data received? | Notes |
|---|---|---|---|---|
| (example) Mirza / [store name] | — | Contacted | No | First real client from FYP1 — good candidate to approach for FYP2 too |
| | | | | |
| | | | | |

## 5. What "Enough Data" Looks Like

There's no hard minimum, but per Phases.md Phase 0's completion criteria:
at least one real, non-trivial dataset beyond AdShield's own limited
internal test/demo data. Realistically, aim for **at least 2–3
participating stores** before moving to Phase 1, since a single store's
traffic patterns risk the model overfitting to one business's specific
visitor profile rather than generalizing.

## 6. Fallback: Public Datasets for Pipeline Prototyping (not a replacement)

While real outreach is ongoing, publicly available labeled click-fraud
datasets (e.g. the TalkingData AdTracking Fraud Detection dataset) can be
used to build and test the ML pipeline itself (feature engineering,
training code, evaluation harness) in parallel — useful for not losing
time while outreach responses trickle in, but explicitly **not** a
substitute for real store data in the final trained model or report. State
this distinction clearly if used.
