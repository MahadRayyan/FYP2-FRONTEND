"""
Simple, explainable, RULE-BASED heuristics only — no ML, per Rules.md #1/#4
("Absolutely no ML work in FYP1"). These thresholds are a starting point,
not a validated fraud model; FYP2 replaces this module with the trained
classifier described in the proposal.

# TODO(project-lead): the exact thresholds below are placeholders I picked
# to make the dashboard demonstrable end-to-end. Rules.md says not to
# silently decide ambiguous fraud-detection logic — please review/adjust
# CLICK_THRESHOLD and RAPID_PAGE_THRESHOLD before this goes in the report.
"""

CLICK_THRESHOLD = 8          # clicks in one session considered suspicious
RAPID_PAGE_WINDOW_SECONDS = 10
RAPID_PAGE_THRESHOLD = 5     # pageviews within RAPID_PAGE_WINDOW_SECONDS


def classify_session_event(session, event_type):
    """
    Returns 'suspicious' or 'legit' for a single tracked pageview/click,
    given the session's running counters (already incremented for this
    event before calling). Never returns 'bot' — that label is reserved
    for confirmed honeypot detections only (see models/event.py).
    """
    if event_type == "click" and session.click_count > CLICK_THRESHOLD:
        return "suspicious"

    if event_type == "pageview" and session.page_count > RAPID_PAGE_THRESHOLD:
        elapsed = (session.last_seen_at - session.started_at).total_seconds()
        if elapsed <= RAPID_PAGE_WINDOW_SECONDS:
            return "suspicious"

    return "legit"


def estimate_budget_saved(bot_click_count, assumed_cpc_usd):
    """
    Rough estimate only, explicitly labeled as such — do not present this
    as a precise figure in the report without caveats.
    """
    return round(bot_click_count * assumed_cpc_usd, 2)
