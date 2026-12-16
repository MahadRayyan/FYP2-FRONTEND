"""
Google Ads API client — IP exclusion via a negative IpBlock campaign
criterion (Google Ads "Exclude IP addresses", campaign level).

REST interface (no gRPC client library, to keep the Render build small):
  POST https://googleads.googleapis.com/{ver}/customers/{cid}/campaignCriteria:mutate
  {"operations": [{"create": {"campaign": "customers/{cid}/campaigns/{id}",
                              "negative": true,
                              "ipBlock": {"ipAddress": "203.0.113.7"}}}]}
Headers: Authorization: Bearer <access token>, developer-token,
         login-customer-id (only when access is through a manager account).

Known platform limits to state honestly in the report:
  * Google allows at most 500 excluded IPs per campaign; the oldest
    exclusions have to be rotated out by the store owner when it fills up.
  * Some campaign types do not accept campaign-level IP exclusions; the API
    returns an error for those, which is written to the audit log.
  * An exclusion stops ads being SHOWN to that IP from then on; it does not
    refund clicks already charged (that is Google's invalid-click process).
"""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from flask import current_app

from app.ad_platforms.base import ExclusionResult, PlatformError, excerpt, http, redact

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/adwords"
API_ROOT = "https://googleads.googleapis.com"

PLATFORM = "google_ads"


def _clean_customer_id(value):
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) != 10:
        raise PlatformError("Google Ads customer IDs have 10 digits (e.g. 123-456-7890).")
    return digits


def authorization_url(state, redirect_uri):
    cfg = current_app.config
    if not cfg.get("GOOGLE_OAUTH_CLIENT_ID"):
        raise PlatformError("GOOGLE_OAUTH_CLIENT_ID is not configured.")
    params = {
        "client_id": cfg["GOOGLE_OAUTH_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",  # we need a refresh token
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def exchange_code(code, redirect_uri):
    cfg = current_app.config
    resp = http("POST", TOKEN_URL, data={
        "code": code,
        "client_id": cfg["GOOGLE_OAUTH_CLIENT_ID"],
        "client_secret": cfg["GOOGLE_OAUTH_CLIENT_SECRET"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    })
    if resp.status_code != 200:
        raise PlatformError(f"Google token exchange failed ({resp.status_code}): {excerpt(resp, 300)}")
    body = resp.json()
    if not body.get("refresh_token"):
        raise PlatformError("Google did not return a refresh token; remove the app's access and reconnect.")
    return {"long_lived_token": body["refresh_token"], "expires_at": None}


def _access_token(refresh_token):
    cfg = current_app.config
    resp = http("POST", TOKEN_URL, data={
        "client_id": cfg["GOOGLE_OAUTH_CLIENT_ID"],
        "client_secret": cfg["GOOGLE_OAUTH_CLIENT_SECRET"],
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    })
    if resp.status_code != 200:
        raise PlatformError(f"Google token refresh failed ({resp.status_code}): {excerpt(resp, 300)}")
    return resp.json()["access_token"]


def _headers(access_token, config):
    cfg = current_app.config
    if not cfg.get("GOOGLE_ADS_DEVELOPER_TOKEN"):
        raise PlatformError("GOOGLE_ADS_DEVELOPER_TOKEN is not configured.")
    headers = {
        "Authorization": f"Bearer {access_token}",
        "developer-token": cfg["GOOGLE_ADS_DEVELOPER_TOKEN"],
        "Content-Type": "application/json",
    }
    if config.get("loginCustomerId"):
        headers["login-customer-id"] = _clean_customer_id(config["loginCustomerId"])
    return headers


def build_mutate_request(customer_id, campaign_ids, ip):
    """Pure function: the exact request body/URL that would be sent."""
    cid = _clean_customer_id(customer_id)
    if not campaign_ids:
        raise PlatformError("No campaigns selected for IP exclusion.")
    version = current_app.config["GOOGLE_ADS_API_VERSION"]
    ops = [{"create": {"campaign": f"customers/{cid}/campaigns/{str(c).strip()}",
                       "negative": True,
                       "ipBlock": {"ipAddress": ip}}} for c in campaign_ids]
    return {
        "url": f"{API_ROOT}/{version}/customers/{cid}/campaignCriteria:mutate",
        # partialFailure: one full/unsupported campaign must not stop the rest
        "body": {"operations": ops, "partialFailure": True},
    }


def list_campaigns(refresh_token, config):
    """Used by the dashboard so the owner can pick campaigns (GAQL search)."""
    cid = _clean_customer_id(config.get("customerId"))
    version = current_app.config["GOOGLE_ADS_API_VERSION"]
    resp = http("POST", f"{API_ROOT}/{version}/customers/{cid}/googleAds:search",
                headers=_headers(_access_token(refresh_token), config),
                json={"query": "SELECT campaign.id, campaign.name, campaign.status, "
                               "campaign.advertising_channel_type FROM campaign "
                               "WHERE campaign.status != 'REMOVED'"})
    if resp.status_code != 200:
        raise PlatformError(f"Campaign list failed ({resp.status_code}): {excerpt(resp, 300)}")
    return [{"id": r["campaign"]["id"], "name": r["campaign"]["name"],
             "status": r["campaign"]["status"], "type": r["campaign"].get("advertisingChannelType")}
            for r in resp.json().get("results", [])]


def exclude_ip(ip, connection, refresh_token, mode):
    config = connection.config()
    try:
        req = build_mutate_request(config.get("customerId") or connection.account_id,
                                   config.get("campaignIds") or [], ip)
    except PlatformError as exc:
        return ExclusionResult("skipped", str(exc))
    summary = redact({"url": req["url"], "body": req["body"], "mode": mode})

    if mode == "mock":
        return ExclusionResult("mock_success", f"Would exclude {ip} from {len(req['body']['operations'])} campaign(s)",
                               summary, "mock mode: no request sent")
    try:
        resp = http("POST", req["url"], headers=_headers(_access_token(refresh_token), config), json=req["body"])
    except PlatformError as exc:
        return ExclusionResult("failed", str(exc)[:255], summary)
    except Exception as exc:  # network errors etc.
        return ExclusionResult("failed", f"{type(exc).__name__}: {exc}"[:255], summary)

    body_text = excerpt(resp)
    if resp.status_code != 200:
        return ExclusionResult("failed", f"HTTP {resp.status_code}", summary, body_text)
    data = resp.json() if resp.content else {}
    if data.get("partialFailureError"):
        created = len([r for r in data.get("results", []) if r.get("resourceName")])
        status = "success" if created else "failed"
        return ExclusionResult(status, f"partial failure: {created}/{len(req['body']['operations'])} created",
                               summary, body_text)
    return ExclusionResult("success", f"Excluded {ip} from {len(data.get('results', []))} campaign(s)",
                           summary, body_text)


def token_expiry_from_now(seconds):
    return datetime.now(timezone.utc) + timedelta(seconds=int(seconds or 0))
