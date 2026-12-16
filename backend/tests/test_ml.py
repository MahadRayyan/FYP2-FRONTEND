"""FYP2 Phase 3/4 — feature consistency and live ML scoring."""
import math
import os
from datetime import datetime, timedelta, timezone

import pytest

from app.ml import features as F
from app.ml.history import summarise

MODEL_PRESENT = os.path.exists(os.path.join(os.path.dirname(__file__), "..", "app", "ml", "artifacts", "model.ubj"))


def _signup(client, email="owner@store.com"):
    return client.post("/api/auth/signup", json={"storeName": "S", "email": email, "platform": "Shopify",
                                                 "password": "supersecret"}).get_json()


# ---- feature spec ---------------------------------------------------------------

def test_vector_length_and_missing_is_nan_not_zero():
    v = F.vectorize({})
    assert len(v) == len(F.FEATURE_NAMES)
    idx = F.FEATURE_NAMES.index("scroll_depth_pct")
    assert math.isnan(v[idx])  # "not observed" must not look like "scrolled 0%"


def test_known_values_encoded():
    rec = {"user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 "
                         "(KHTML, like Gecko) Version/18.6 Mobile/15E148 Safari/604.1",
           "screen_res": "390x844", "click_count": 3, "duration_sec": 30, "ip_type": "datacenter",
           "referrer_domain": "www.google.com", "data_capture": "tracker_js"}
    v = dict(zip(F.FEATURE_NAMES, F.vectorize(rec)))
    assert v["os=iOS"] == 1.0 and v["os=macOS"] == 0.0  # the FYP1 iOS bug must not leak into features
    assert v["device_category=mobile"] == 1.0
    assert v["screen_w"] == 390 and v["screen_h"] == 844
    assert v["click_rate_per_min"] == pytest.approx(6.0)
    assert v["ip_datacenter"] == 1.0
    assert v["referrer_kind=search"] == 1.0
    assert v["traffic_medium=organic"] == 1.0
    assert v["js_ran"] == 1.0


def test_non_datacenter_ip_is_unknown_not_zero():
    v = dict(zip(F.FEATURE_NAMES, F.vectorize({"ip_type": "residential"})))
    assert math.isnan(v["ip_datacenter"])


@pytest.mark.parametrize("domain,kind", [("", "none"), ("www.google.com", "search"), ("m.facebook.com", "social"),
                                         ("googleads.g.doubleclick.net", "ad_network"),
                                         ("com.cleaner.boost.pro", "app"), ("blog.example.org", "other")])
def test_referrer_kind(domain, kind):
    assert F.referrer_kind(domain) == kind


def test_forbidden_columns_are_not_features():
    forbidden = {"label", "label_source", "honeypot_triggered", "heuristic_flags", "heuristic_flag_count",
                 "sim_actor_type", "honeypot_present"}
    assert not forbidden & {n.split("=")[0] for n in F.FEATURE_NAMES}


def test_live_history_matches_offline_aggregates():
    pd = pytest.importorskip("pandas")
    from ml.aggregates import ip_history

    t0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
    rows = [(0, "1.1.1.1", 2.0, 0, 1), (10, "1.1.1.1", 60.0, 50, 3), (20, "2.2.2.2", 9.0, 10, 1),
            (30, "1.1.1.1", 4.0, None, 2), (60 * 25, "1.1.1.1", 100.0, 80, 4)]  # last one: >24 h later
    df = pd.DataFrame({"collected_at": [t0 + timedelta(minutes=m) for m, *_ in rows],
                       "store_id": "s", "ip": [r[1] for r in rows], "duration_sec": [r[2] for r in rows],
                       "scroll_depth_pct": [r[3] for r in rows], "page_count": [r[4] for r in rows]})
    offline = ip_history(df)
    for i in range(len(df)):
        prior = [(df.collected_at[j], df.collected_at[j], df.page_count[j], df.duration_sec[j],
                  None if pd.isna(df.scroll_depth_pct[j]) else df.scroll_depth_pct[j])
                 for j in range(i) if df.ip[j] == df.ip[i]
                 and df.collected_at[j] >= df.collected_at[i] - timedelta(hours=24)]
        live = summarise(prior)
        for col in ("ip24_prior", "ip24_dur", "ip24_scr", "ip24_pg", "ip24_short"):
            a, b = offline[col].iloc[i], live[col]
            if b is None:
                assert pd.isna(a) or (col == "ip24_prior" and a == 0), (i, col, a, b)
            else:
                assert a == pytest.approx(b), (i, col, a, b)


# ---- live scoring -----------------------------------------------------------------

pytestmark_model = pytest.mark.skipif(not MODEL_PRESENT, reason="run ml/train.py first")

BOT_UA = "python-requests/2.31.0"
HUMAN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/137.0.0.0 Safari/537.36")


@pytestmark_model
def test_event_gets_ml_score_and_dashboard_shows_it(client, app):
    data = _signup(client)
    site, tok = data["user"]["siteId"], data["accessToken"]
    r = client.post("/api/event", json={"site_id": site, "session_key": "h1", "type": "pageview", "url": "https://s/"},
                    headers={"User-Agent": HUMAN_UA})
    assert r.status_code == 201
    events = client.get("/api/dashboard/events", headers={"Authorization": f"Bearer {tok}"}).get_json()["events"]
    assert events[0]["label"] == "legit"  # FYP1 label untouched
    ml = events[0]["ml"]
    assert 0 <= ml["riskScore"] <= 100 and ml["tier"] in ("low", "medium", "high")
    summary = client.get("/api/dashboard/summary", headers={"Authorization": f"Bearer {tok}"}).get_json()
    assert summary["mlScoredSessions"] == 1
    assert summary["legitClicks"] == 1  # FYP1 keys unchanged


@pytestmark_model
def test_summary_updates_behaviour_and_rescores(client, app):
    from app.models import MlScore, SessionBehavior

    site = _signup(client)["user"]["siteId"]
    client.post("/api/event", json={"site_id": site, "session_key": "h2", "type": "pageview"},
                headers={"User-Agent": HUMAN_UA})
    human = {"duration_sec": 95, "scroll_depth_pct": 70, "pointer_moves": 340, "pointer_straightness": 0.3,
             "first_click_delay_ms": 4200, "click_interval_mean_ms": 9000, "click_interval_cv": 1.1,
             "rage_clicks": 0, "dead_clicks": 1, "js_errors": 0, "screen_res": "1920x1080", "language": "en-US",
             "local_hour": 21, "day_of_week": 2, "is_returning": True, "landing_page_long": True,
             "referrer": "https://www.google.com/", "gclid": False, "fbclid": False, "fp": "fpjs:abc"}
    r = client.post("/api/event", json={"site_id": site, "session_key": "h2", "type": "summary", "m": human},
                    headers={"User-Agent": HUMAN_UA})
    assert r.status_code == 200
    with app.app_context():
        b = SessionBehavior.query.one()
        assert b.scroll_depth_pct == 70 and b.referrer_domain == "www.google.com"
        assert b.fp_hash and "abc" not in b.fp_hash  # stored only as a salted hash
        assert MlScore.query.one().tier == "low"


@pytestmark_model
def test_scripted_bot_scores_higher_than_human(client, app):
    from app.models import MlScore, TrackingSession

    site = _signup(client)["user"]["siteId"]
    client.post("/api/event", json={"site_id": site, "session_key": "human", "type": "pageview"},
                headers={"User-Agent": HUMAN_UA}, environ_base={"REMOTE_ADDR": "198.51.100.7"})
    client.post("/api/event", json={"site_id": site, "session_key": "human", "type": "summary",
                                    "m": {"duration_sec": 80, "scroll_depth_pct": 65, "pointer_moves": 300,
                                          "pointer_straightness": 0.3, "click_interval_cv": 1.0,
                                          "screen_res": "1920x1080", "referrer": "https://www.google.com/"}},
                headers={"User-Agent": HUMAN_UA}, environ_base={"REMOTE_ADDR": "198.51.100.7"})
    for i in range(12):  # burst of scripted sessions from one IP
        client.post("/api/event", json={"site_id": site, "session_key": f"bot{i}", "type": "pageview"},
                    headers={"User-Agent": BOT_UA}, environ_base={"REMOTE_ADDR": "203.0.113.99"})
        for _ in range(10):
            client.post("/api/event", json={"site_id": site, "session_key": f"bot{i}", "type": "click"},
                        headers={"User-Agent": BOT_UA}, environ_base={"REMOTE_ADDR": "203.0.113.99"})
    with app.app_context():
        human = MlScore.query.join(TrackingSession, TrackingSession.id == MlScore.session_id) \
            .filter(TrackingSession.session_key == "human").one()
        bot = MlScore.query.join(TrackingSession, TrackingSession.id == MlScore.session_id) \
            .filter(TrackingSession.session_key == "bot11").one()
        assert bot.risk_score > human.risk_score
        # The deployed scorer rescales to natural class shares (prior shift),
        # which makes "high" deliberately conservative (about 98% precise on
        # the test month). A JS-less burst is flagged, at least as "medium";
        # only the honeypot confirms a bot outright.
        assert human.tier == "low"
        assert bot.tier in ("medium", "high")
        assert bot.risk_score >= 40


def test_scoring_failure_never_breaks_fyp1(client, app, monkeypatch):
    import app.ml.scorer as scorer

    def boom(*a, **k):
        raise RuntimeError("model exploded")

    monkeypatch.setattr(scorer, "predict_record", boom)
    site = _signup(client)["user"]["siteId"]
    r = client.post("/api/event", json={"site_id": site, "session_key": "x", "type": "pageview"})
    assert r.status_code == 201
    from app.models import TrafficEvent

    with app.app_context():
        assert TrafficEvent.query.count() == 1


def test_ml_disabled_returns_no_score(app, client):
    app.config["ML_ENABLED"] = False
    site = _signup(client)["user"]["siteId"]
    client.post("/api/event", json={"site_id": site, "session_key": "x", "type": "pageview"})
    from app.models import MlScore

    with app.app_context():
        assert MlScore.query.count() == 0


def test_summary_for_unknown_session_is_ignored(client, app):
    site = _signup(client)["user"]["siteId"]
    r = client.post("/api/event", json={"site_id": site, "session_key": "nope", "type": "summary", "m": {}})
    assert r.status_code == 200 and r.get_json().get("ignored") is True


def test_summary_does_not_create_traffic_event(client, app):
    from app.models import TrafficEvent

    site = _signup(client)["user"]["siteId"]
    client.post("/api/event", json={"site_id": site, "session_key": "s", "type": "pageview"})
    client.post("/api/event", json={"site_id": site, "session_key": "s", "type": "summary",
                                    "m": {"scroll_depth_pct": 9999, "screen_res": "<script>", "language": 5}})
    with app.app_context():
        assert TrafficEvent.query.count() == 1


def test_untrusted_summary_values_are_clamped(client, app):
    from app.models import SessionBehavior

    site = _signup(client)["user"]["siteId"]
    client.post("/api/event", json={"site_id": site, "session_key": "s", "type": "pageview"})
    client.post("/api/event", json={"site_id": site, "session_key": "s", "type": "summary",
                                    "m": {"scroll_depth_pct": 9999, "screen_res": "<script>", "language": 5,
                                          "pointer_straightness": -3, "local_hour": 99}})
    with app.app_context():
        b = SessionBehavior.query.one()
        assert b.scroll_depth_pct == 100 and b.screen_res is None and b.language is None
        assert b.pointer_straightness == 0 and b.local_hour == 23


@pytestmark_model
def test_ml_model_endpoint(client):
    tok = _signup(client)["accessToken"]
    d = client.get("/api/dashboard/ml/model", headers={"Authorization": f"Bearer {tok}"}).get_json()
    assert d["available"] is True and "synthetic" in d["data_origin"]
    s = client.get("/api/dashboard/ml/sessions?tier=all", headers={"Authorization": f"Bearer {tok}"})
    assert s.status_code == 200
