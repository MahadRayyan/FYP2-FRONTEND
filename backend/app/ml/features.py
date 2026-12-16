"""
FYP2 session feature specification — the SINGLE source of truth for turning a
session record into the model's input vector.

The same `vectorize()` function is used by:
  * the offline training pipeline (ml/train.py), applied row by row to the
    labelled dataset, and
  * the live backend (app/ml/scorer.py), applied to a session assembled from
    the FYP1 `sessions` table plus the FYP2 `session_behavior` table.
Using one function for both is deliberate: it removes train/serve skew,
the most common way a model that looks good offline silently degrades live.

Design.md §3.2 lists the candidate features. Only features the live tracker
(app/static/tracker.js) or the server can actually observe are included, so
the deployed model never sees a feature that is always missing in
production. Deliberately EXCLUDED (see FYP2 report, Methodology):
  * label, label_source, honeypot_triggered — label sources (Design.md §3.3:
    the honeypot outcome must never be a feature),
  * heuristic_flags / heuristic_flag_count — they reproduce the weak-label
    rubric, which would make the model circular,
  * honeypot_present — a strong shortcut in the balanced synthetic data that
    says more about the simulation than about visitor behaviour,
  * sim_actor_type — simulation-only ground truth,
  * country, tz_mismatch, asn_org, campaign_type, search_term_relevance,
    landing_page_type, add_to_cart, purchase, quick_back —
    not observable by the FYP2 tracker/back end without extra services
    (GeoIP, Ads reports, e-commerce hooks). They can be added later if those
    sources are connected; until then including them would create skew.

Pure Python, no numpy/pandas, so the Flask back end needs no extra
dependencies to build features.
"""

import math

from app.services.ua_parser import parse_user_agent, device_category, browser_major_version

FEATURE_VERSION = "fyp2-features-v2"

NAN = float("nan")

NUMERIC_FEATURES = [
    "duration_sec",
    "event_span_sec",
    "page_count",
    "click_count",
    "click_rate_per_min",
    "first_click_delay_ms",
    "click_interval_mean_ms",
    "click_interval_cv",
    "scroll_depth_pct",
    "pointer_moves",
    "pointer_straightness",
    "rage_clicks",
    "dead_clicks",
    "js_errors",
    "local_hour",
    "day_of_week",
    "is_weekend",
    "is_returning",
    "sessions_same_ip_1h",
    "sessions_same_ip_24h",
    "browser_version",
    "screen_w",
    "screen_h",
    "gclid_present",
    "fbclid_present",
    "is_paid",
    "js_ran",
    "ua_headless",
    "ua_tool",
    "ua_empty",
    "ip_datacenter",
    "landing_page_long",
    "lang_en",
    "lang_ur",
    # Recent history of the SAME IP on the SAME store (previous 24 h, sessions
    # that started before this one). Computed by ml/aggregates.py offline and
    # by app/ml/scorer.py live (SQL); tests check the two agree.
    "ip24_prior",
    "ip24_dur",
    "ip24_scr",
    "ip24_pg",
    "ip24_short",
]

CATEGORICAL_FEATURES = {
    "device_category": ["mobile", "desktop", "tablet", "unknown"],
    "browser": ["Chrome", "Safari", "Facebook In-App", "Samsung Internet",
                "Firefox", "Edge", "Opera", "Unknown"],
    "os": ["Android", "Windows", "iOS", "macOS", "Linux", "Unknown"],
    "traffic_medium": ["cpc", "(none)", "referral", "organic", "email"],
    "referrer_kind": ["none", "search", "social", "ad_network", "app", "other"],
}

FEATURE_NAMES = list(NUMERIC_FEATURES) + [
    f"{name}={value}" for name, values in CATEGORICAL_FEATURES.items() for value in values
]

_TOOL_UA_MARKERS = (
    "python-requests", "python-urllib", "curl/", "wget/", "go-http-client",
    "java/", "okhttp", "scrapy", "httpclient", "node-fetch", "axios/", "libwww",
    "phantomjs", "selenium", "puppeteer", "playwright", "bot", "spider", "crawler",
)

_SEARCH_DOMAINS = ("google.", "bing.", "yahoo.", "duckduckgo.", "yandex.", "baidu.", "ecosia.")
_SOCIAL_DOMAINS = ("facebook.", "instagram.", "t.co", "twitter.", "x.com", "tiktok.",
                   "linkedin.", "pinterest.", "youtube.", "reddit.", "lnkd.in", "fb.me")
_AD_DOMAINS = ("doubleclick.", "googlesyndication.", "googleadservices.", "adservice.",
               "taboola.", "outbrain.", "adnxs.", "criteo.", "admob.", "applovin.", "unity3d.")
_APP_PREFIXES = ("com.", "net.", "org.", "io.", "android-app:")


def _num(value):
    """Coerce to float; None / '' / pandas NA / NaN -> NaN."""
    if value is None or value == "":
        return NAN
    try:
        out = float(value)
    except (TypeError, ValueError):
        return NAN
    return out if math.isfinite(out) else NAN


def _flag(value):
    """Boolean-ish -> 1.0 / 0.0, unknown -> NaN."""
    if value is None or value == "":
        return NAN
    if isinstance(value, str):
        return 1.0 if value.strip().lower() in ("1", "true", "yes") else 0.0
    try:
        if value != value:  # NaN / NA
            return NAN
    except TypeError:  # pandas.NA raises on bool()
        return NAN
    try:
        return 1.0 if bool(value) else 0.0
    except TypeError:
        return NAN


def referrer_kind(domain):
    d = (domain or "").strip().lower()
    if not d:
        return "none"
    if d.startswith(_APP_PREFIXES) and not d.startswith("www."):
        return "app"
    if any(m in d for m in _AD_DOMAINS):
        return "ad_network"
    if any(m in d for m in _SEARCH_DOMAINS):
        return "search"
    if any(m in d for m in _SOCIAL_DOMAINS):
        return "social"
    return "other"


def derive_traffic_medium(utm_medium=None, gclid=False, fbclid=False, referrer_domain=None):
    """Live-side equivalent of GA4's session medium (used when the tracker
    supplies raw UTM/referrer data rather than a ready-made medium)."""
    m = (utm_medium or "").strip().lower()
    if m in ("cpc", "ppc", "paid", "paidsearch", "paid_social", "paidsocial", "display", "cpm"):
        return "cpc"
    if m == "email":
        return "email"
    if gclid or fbclid:
        return "cpc"
    kind = referrer_kind(referrer_domain)
    if kind == "none":
        return "(none)"
    if kind == "search":
        return "organic"
    return "referral"


def _lang(value, prefix):
    if not value or not isinstance(value, str):
        return NAN
    return 1.0 if value.strip().lower().startswith(prefix) else 0.0


def _screen(res):
    if not res or not isinstance(res, str) or "x" not in res:
        return NAN, NAN
    w, _, h = res.partition("x")
    return _num(w), _num(h)


def build_feature_dict(rec):
    """
    rec: a session record using the dataset column names (DATASHEET.md §5).
    Missing keys are treated as unknown (NaN), never as zero — "we did not
    observe scroll depth" is different from "scroll depth was 0".
    """
    ua = rec.get("user_agent") or ""
    ua_lower = ua.lower()
    browser, os_name = parse_user_agent(ua)
    screen_w, screen_h = _screen(rec.get("screen_res"))

    clicks = _num(rec.get("click_count"))
    duration = _num(rec.get("duration_sec"))
    rate = _num(rec.get("click_rate_per_min"))
    if math.isnan(rate) and not math.isnan(clicks) and not math.isnan(duration):
        rate = clicks / max(duration, 1.0) * 60.0

    ip_type = rec.get("ip_type")
    # Datacenter detection is only possible for IPs on a known cloud range
    # list (app/services/ip_intel.py). Anything else is "not known", not "not
    # datacenter" — so the feature is 1.0 or NaN, never 0.0.
    ip_dc = 1.0 if ip_type == "datacenter" else NAN

    js_ran = rec.get("data_capture")
    js_ran = NAN if js_ran is None else (1.0 if js_ran == "tracker_js" else 0.0)

    traffic_medium = rec.get("traffic_medium")
    if not traffic_medium:
        traffic_medium = derive_traffic_medium(
            rec.get("utm_medium"), rec.get("gclid_present"), rec.get("fbclid_present"),
            rec.get("referrer_domain"),
        )

    feats = {
        "duration_sec": duration,
        "event_span_sec": _num(rec.get("event_span_sec")),
        "page_count": _num(rec.get("page_count")),
        "click_count": clicks,
        "click_rate_per_min": rate,
        "first_click_delay_ms": _num(rec.get("first_click_delay_ms")),
        "click_interval_mean_ms": _num(rec.get("click_interval_mean_ms")),
        "click_interval_cv": _num(rec.get("click_interval_cv")),
        "scroll_depth_pct": _num(rec.get("scroll_depth_pct")),
        "pointer_moves": _num(rec.get("pointer_moves")),
        "pointer_straightness": _num(rec.get("pointer_straightness")),
        "rage_clicks": _num(rec.get("rage_clicks")),
        "dead_clicks": _num(rec.get("dead_clicks")),
        "js_errors": _num(rec.get("js_errors")),
        "local_hour": _num(rec.get("local_hour")),
        "day_of_week": _num(rec.get("day_of_week")),
        "is_weekend": _flag(rec.get("is_weekend")),
        "is_returning": _flag(rec.get("is_returning")),
        "sessions_same_ip_1h": _num(rec.get("sessions_same_ip_1h")),
        "sessions_same_ip_24h": _num(rec.get("sessions_same_ip_24h")),
        "browser_version": _num(browser_major_version(ua)),
        "screen_w": screen_w,
        "screen_h": screen_h,
        "gclid_present": _flag(rec.get("gclid_present")),
        "fbclid_present": _flag(rec.get("fbclid_present")),
        "is_paid": _flag(rec.get("is_paid")),
        "js_ran": js_ran,
        "ua_headless": 1.0 if "headless" in ua_lower else 0.0,
        "ua_tool": 1.0 if any(m in ua_lower for m in _TOOL_UA_MARKERS) else 0.0,
        "ua_empty": 0.0 if ua.strip() else 1.0,
        "ip_datacenter": ip_dc,
        "landing_page_long": _flag(rec.get("landing_page_long")),
        "lang_en": _lang(rec.get("language"), "en"),
        "lang_ur": _lang(rec.get("language"), "ur"),
        "ip24_prior": _num(rec.get("ip24_prior")),
        "ip24_dur": _num(rec.get("ip24_dur")),
        "ip24_scr": _num(rec.get("ip24_scr")),
        "ip24_pg": _num(rec.get("ip24_pg")),
        "ip24_short": _num(rec.get("ip24_short")),
    }
    cats = {
        "device_category": device_category(ua),
        "browser": browser,
        "os": os_name,
        "traffic_medium": traffic_medium,
        "referrer_kind": referrer_kind(rec.get("referrer_domain")),
    }
    return feats, cats


def vectorize(rec):
    """Session record -> list[float] in FEATURE_NAMES order."""
    feats, cats = build_feature_dict(rec)
    row = [feats[name] for name in NUMERIC_FEATURES]
    for name, values in CATEGORICAL_FEATURES.items():
        current = cats.get(name)
        row.extend(1.0 if current == v else 0.0 for v in values)
    return row
