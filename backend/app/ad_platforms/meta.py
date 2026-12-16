"""
Meta (Facebook/Instagram) Marketing API client.

IMPORTANT DEVIATION (logged in Memory.md, explained in the report): Meta's
ad platform has NO IP-address exclusion — there is no Marketing API field or
Ads Manager setting that excludes an IP from ad delivery. PRD.md objective
#4 / Phases.md Phase 5 assumed one exists. The closest real mechanism, and
the one commercial click-fraud tools use for Meta, is an AUDIENCE exclusion:

  1. On every honeypot-confirmed detection, send a server-side
     Conversions API event "AdShieldInvalidTraffic" for the store's pixel,
     carrying the bot's IP and user agent (and _fbp/_fbc browser ids if the
     tracker saw them):
        POST /{ver}/{pixel_id}/events
  2. Once, at setup: create a Website Custom Audience whose rule is
     "people who triggered AdShieldInvalidTraffic in the last 180 days":
        POST /{ver}/act_{ad_account_id}/customaudiences
  3. Once, at setup: add that audience to excluded_custom_audiences in the
     targeting of each ad set the owner selects:
        POST /{ver}/{ad_set_id}   (targeting read-modify-write)

Honest limits: Meta matches the event to its own users probabilistically
(IP + user agent alone match poorly; _fbp/_fbc help). A bot that Meta cannot
match to an account is simply not in the audience. So, unlike Google Ads,
there is no per-IP confirmation in Meta's UI — only audience size, and Meta
hides sizes below ~1,000. Sending a visitor's IP to Meta is also a
data-sharing step: it is only done for honeypot-confirmed bots, and only
after the store owner explicitly connects Meta (Rules.md #5, Design.md §5).

Sandbox: Meta's Events Manager "Test events" tab shows events sent with a
test_event_code without affecting audiences (META_TEST_EVENT_CODE).
"""
import time
from urllib.parse import urlencode

from flask import current_app

from app.ad_platforms.base import ExclusionResult, PlatformError, excerpt, http, redact

GRAPH = "https://graph.facebook.com"
DIALOG = "https://www.facebook.com"
SCOPES = "ads_management,ads_read,business_management"
EVENT_NAME = "AdShieldInvalidTraffic"
AUDIENCE_NAME = "AdShield — honeypot-confirmed bots (exclude)"
RETENTION_SECONDS = 180 * 24 * 3600

PLATFORM = "meta"


def _v():
    return current_app.config["META_GRAPH_API_VERSION"]


def _clean_account(value):
    digits = "".join(ch for ch in str(value or "").replace("act_", "") if ch.isdigit())
    if not digits:
        raise PlatformError("Meta ad account ID is required (digits, with or without act_).")
    return digits


def authorization_url(state, redirect_uri):
    cfg = current_app.config
    if not cfg.get("META_APP_ID"):
        raise PlatformError("META_APP_ID is not configured.")
    params = {"client_id": cfg["META_APP_ID"], "redirect_uri": redirect_uri, "state": state,
              "scope": SCOPES, "response_type": "code"}
    return f"{DIALOG}/{_v()}/dialog/oauth?{urlencode(params)}"


def exchange_code(code, redirect_uri):
    """Code -> short-lived user token -> long-lived (~60 day) user token."""
    cfg = current_app.config
    resp = http("GET", f"{GRAPH}/{_v()}/oauth/access_token", params={
        "client_id": cfg["META_APP_ID"], "client_secret": cfg["META_APP_SECRET"],
        "redirect_uri": redirect_uri, "code": code})
    if resp.status_code != 200:
        raise PlatformError(f"Meta token exchange failed ({resp.status_code}): {excerpt(resp, 300)}")
    short = resp.json()["access_token"]
    resp = http("GET", f"{GRAPH}/{_v()}/oauth/access_token", params={
        "grant_type": "fb_exchange_token", "client_id": cfg["META_APP_ID"],
        "client_secret": cfg["META_APP_SECRET"], "fb_exchange_token": short})
    if resp.status_code != 200:
        raise PlatformError(f"Meta long-lived token exchange failed ({resp.status_code}): {excerpt(resp, 300)}")
    body = resp.json()
    return {"long_lived_token": body["access_token"], "expires_in": body.get("expires_in")}


def build_event_request(pixel_id, ip, user_agent, fbp=None, fbc=None, event_time=None, test_event_code=None):
    """Pure function: the Conversions API request that would be sent."""
    if not pixel_id:
        raise PlatformError("No Meta pixel (dataset) ID configured.")
    user_data = {"client_ip_address": ip, "client_user_agent": user_agent or "unknown"}
    if fbp:
        user_data["fbp"] = fbp
    if fbc:
        user_data["fbc"] = fbc
    body = {"data": [{
        "event_name": EVENT_NAME,
        "event_time": int(event_time or time.time()),
        "action_source": "website",
        "user_data": user_data,
        "custom_data": {"source": "adshield_honeypot", "confidence": "honeypot_confirmed"},
    }]}
    if test_event_code:
        body["test_event_code"] = test_event_code
    return {"url": f"{GRAPH}/{_v()}/{pixel_id}/events", "body": body}


def build_audience_request(ad_account_id, pixel_id):
    acct = _clean_account(ad_account_id)
    rule = {"inclusions": {"operator": "or", "rules": [{
        "event_sources": [{"id": str(pixel_id), "type": "pixel"}],
        "retention_seconds": RETENTION_SECONDS,
        "filter": {"operator": "and", "filters": [{"field": "event", "operator": "eq", "value": EVENT_NAME}]},
    }]}}
    return {"url": f"{GRAPH}/{_v()}/act_{acct}/customaudiences",
            "body": {"name": AUDIENCE_NAME, "rule": rule, "prefill": True,
                     "description": "Visitors AdShield confirmed as bots via its honeypot trap."}}


def ensure_audience_and_exclusions(token, config):
    """One-time setup (sandbox/live). Returns updated config."""
    import json

    config = dict(config)
    if not config.get("audienceId"):
        req = build_audience_request(config.get("adAccountId"), config.get("pixelId"))
        body = dict(req["body"], rule=json.dumps(req["body"]["rule"]), access_token=token)
        resp = http("POST", req["url"], data=body)
        if resp.status_code != 200:
            raise PlatformError(f"Custom audience creation failed ({resp.status_code}): {excerpt(resp, 300)}")
        config["audienceId"] = resp.json()["id"]
    applied = []
    for adset in config.get("adSetIds") or []:
        resp = http("GET", f"{GRAPH}/{_v()}/{adset}", params={"fields": "targeting", "access_token": token})
        if resp.status_code != 200:
            raise PlatformError(f"Reading ad set {adset} failed ({resp.status_code}): {excerpt(resp, 300)}")
        targeting = resp.json().get("targeting", {})
        excluded = targeting.get("excluded_custom_audiences", [])
        if not any(str(a.get("id")) == str(config["audienceId"]) for a in excluded):
            excluded.append({"id": config["audienceId"]})
            targeting["excluded_custom_audiences"] = excluded
            resp = http("POST", f"{GRAPH}/{_v()}/{adset}",
                        data={"targeting": json.dumps(targeting), "access_token": token})
            if resp.status_code != 200:
                raise PlatformError(f"Updating ad set {adset} failed ({resp.status_code}): {excerpt(resp, 300)}")
        applied.append(adset)
    config["excludedOnAdSets"] = applied
    return config


def exclude_ip(ip, connection, token, mode, user_agent=None):
    config = connection.config()
    test_code = current_app.config.get("META_TEST_EVENT_CODE") if mode == "sandbox" else None
    try:
        req = build_event_request(config.get("pixelId"), ip, user_agent, test_event_code=test_code)
    except PlatformError as exc:
        return ExclusionResult("skipped", str(exc))
    summary = redact({"url": req["url"], "body": req["body"], "mode": mode,
                      "audienceId": config.get("audienceId"), "adSets": config.get("excludedOnAdSets")})
    if mode == "mock":
        return ExclusionResult("mock_success",
                               f"Would send {EVENT_NAME} for {ip}; Meta adds matched users to the excluded audience",
                               summary, "mock mode: no request sent")
    try:
        resp = http("POST", req["url"], json=dict(req["body"], access_token=token))
    except Exception as exc:
        return ExclusionResult("failed", f"{type(exc).__name__}: {exc}"[:255], summary)
    text = excerpt(resp)
    if resp.status_code != 200:
        return ExclusionResult("failed", f"HTTP {resp.status_code}", summary, text)
    received = (resp.json() or {}).get("events_received", 0)
    detail = f"Conversions API accepted {received} event(s)" + (" (test event)" if test_code else "")
    return ExclusionResult("success" if received else "failed", detail, summary, text)
