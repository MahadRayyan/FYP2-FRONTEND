"""
Phase 4 — live ML risk scoring (additive signal, Design.md §1).

    score_session(session) -> MlScore | None

* Loads the XGBoost model saved by ml/train.py once per process.
* Builds the feature vector with app/ml/features.py — the SAME code used in
  training — from the FYP1 `sessions` row, the FYP2 `session_behavior` row
  and the live per-IP history (app/ml/history.py).
* Corrects the class-balanced model's probabilities to realistic class
  shares (prior shift) before turning them into a 0–100 risk score.
* Never raises into the request: any failure is logged and the FYP1 flow
  carries on exactly as before (Rules.md #2).

The model only ever ADDS a score. It never writes the FYP1 label, never
blocks an IP and never triggers an ad-platform exclusion — those stay tied to
honeypot-confirmed detections (Design.md §5, Rules.md #3/#4).
"""
import json
import logging
import math
import os
import threading
from datetime import datetime, timezone

from flask import current_app

from app.extensions import db
from app.ml.features import FEATURE_NAMES, FEATURE_VERSION, vectorize
from app.ml.history import ip_history
from app.models import MlScore, SessionBehavior

logger = logging.getLogger("adshield.ml")

_lock = threading.Lock()
_cache = {}

TIER_BY_LABEL = {"legit": "low", "suspicious": "medium", "probable_bot": "high", "bot": "high"}

READABLE = {
    "js_ran": "no JavaScript execution",
    "ip_datacenter": "datacenter / cloud IP",
    "sessions_same_ip_1h": "many sessions from this IP (1 h)",
    "sessions_same_ip_24h": "many sessions from this IP (24 h)",
    "ip24_prior": "repeat traffic from this IP",
    "ip24_short": "IP's earlier sessions were very short",
    "ip24_dur": "IP's earlier sessions duration",
    "ip24_scr": "IP's earlier scroll depth",
    "ip24_pg": "IP's earlier pages per session",
    "duration_sec": "session duration",
    "event_span_sec": "time between first and last event",
    "scroll_depth_pct": "scroll depth",
    "pointer_moves": "pointer movement",
    "pointer_straightness": "unnaturally straight pointer path",
    "click_interval_cv": "machine-regular click timing",
    "click_interval_mean_ms": "click rhythm",
    "first_click_delay_ms": "time to first click",
    "click_rate_per_min": "click rate",
    "click_count": "click count",
    "page_count": "pages viewed",
    "rage_clicks": "rage clicks",
    "dead_clicks": "dead clicks",
    "js_errors": "JavaScript errors",
    "ua_headless": "headless browser user agent",
    "ua_tool": "automation tool user agent",
    "ua_empty": "empty user agent",
    "screen_w": "screen size",
    "screen_h": "screen size",
    "is_returning": "first-time visitor",
    "gclid_present": "paid click (gclid)",
    "fbclid_present": "paid click (fbclid)",
    "is_paid": "paid traffic",
    "local_hour": "time of day",
}


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _model_dir():
    return current_app.config.get("ML_MODEL_DIR")


def load_model():
    """Returns (booster, meta) or (None, None) if no model is available."""
    path = _model_dir()
    with _lock:
        if path in _cache:
            return _cache[path]
        booster, meta = None, None
        model_file = os.path.join(path, "model.ubj")
        meta_file = os.path.join(path, "model_meta.json")
        try:
            import xgboost as xgb

            with open(meta_file) as fh:
                meta = json.load(fh)
            if meta.get("feature_names") != FEATURE_NAMES:
                raise ValueError(
                    f"model expects {meta.get('feature_version')} features, code provides {FEATURE_VERSION}")
            booster = xgb.Booster()
            booster.load_model(model_file)
        except Exception:
            logger.exception("ML model unavailable at %s — ML risk scores disabled", path)
            booster, meta = None, None
        _cache[path] = (booster, meta)
        return booster, meta


def model_info():
    _, meta = load_model()
    if not meta:
        return None
    return {k: meta.get(k) for k in ("model_version", "feature_version", "data_origin", "trained_at",
                                     "test_summary", "note", "labels")}


def build_record(session, behavior, history):
    """Session record using dataset column names (DATASHEET.md §5)."""
    started = _aware(session.started_at)
    last_seen = _aware(session.last_seen_at) or started
    span = max((last_seen - started).total_seconds(), 0.0) if started and last_seen else None
    rec = {
        "user_agent": session.user_agent or "",
        "page_count": session.page_count,
        "click_count": session.click_count,
        "event_span_sec": span,
        "data_capture": "tracker_js",  # every live session comes from embed.js
        "sessions_same_ip_1h": None,
        "sessions_same_ip_24h": None,
    }
    if behavior is not None:
        rec.update({
            "duration_sec": behavior.duration_sec,
            "scroll_depth_pct": behavior.scroll_depth_pct,
            "pointer_moves": behavior.pointer_moves,
            "pointer_straightness": behavior.pointer_straightness,
            "first_click_delay_ms": behavior.first_click_delay_ms,
            "click_interval_mean_ms": behavior.click_interval_mean_ms,
            "click_interval_cv": behavior.click_interval_cv,
            "rage_clicks": behavior.rage_clicks,
            "dead_clicks": behavior.dead_clicks,
            "js_errors": behavior.js_errors,
            "screen_res": behavior.screen_res,
            "language": behavior.language,
            "local_hour": behavior.local_hour,
            "day_of_week": behavior.day_of_week,
            "is_weekend": None if behavior.day_of_week is None else behavior.day_of_week >= 5,
            "is_returning": behavior.is_returning,
            "landing_page_long": behavior.landing_page_long,
            "referrer_domain": behavior.referrer_domain,
            "utm_medium": behavior.utm_medium,
            "gclid_present": behavior.gclid_present,
            "fbclid_present": behavior.fbclid_present,
            "is_paid": bool(behavior.gclid_present or behavior.fbclid_present
                            or (behavior.utm_medium or "").lower() in ("cpc", "ppc", "paid", "display", "cpm")),
        })
    else:
        rec["duration_sec"] = span
    if history:
        rec.update(history)
        # Burst features: sessions from this IP (including this one).
        rec["sessions_same_ip_24h"] = history.get("ip24_prior", 0) + 1
        rec["sessions_same_ip_1h"] = history.get("ip1_prior", 0) + 1
    from app.services.ip_intel import classify_ip

    rec["ip_type"] = classify_ip(session.ip)
    return rec


def _prior_correct(probs, meta):
    if not current_app.config.get("ML_PRIOR_CORRECTION", True):
        return probs
    train = meta.get("train_priors") or {}
    natural = meta.get("natural_priors") or {}
    labels = meta["labels"]
    adj = [p * natural.get(l, 0.25) / max(train.get(l, 0.25), 1e-9) for p, l in zip(probs, labels)]
    total = sum(adj) or 1.0
    return [a / total for a in adj]


def predict_record(rec):
    """rec -> dict(probabilities, label, tier, risk_score, top_signals) or None."""
    booster, meta = load_model()
    if booster is None:
        return None
    import numpy as np
    import xgboost as xgb

    row = np.asarray([vectorize(rec)], dtype=np.float32)
    dm = xgb.DMatrix(row, missing=math.nan)
    raw = booster.predict(dm)[0].tolist()
    probs = _prior_correct(raw, meta)
    labels = meta["labels"]
    p = dict(zip(labels, probs))
    label = max(p, key=p.get)
    risk = 100.0 * (p.get("bot", 0) + p.get("probable_bot", 0) + 0.5 * p.get("suspicious", 0))

    signals = []
    try:
        contrib = booster.predict(dm, pred_contribs=True)[0]  # (classes, features+1)
        hi = [labels.index("bot"), labels.index("probable_bot")]
        push = contrib[hi, :-1].sum(axis=0) - contrib[labels.index("legit"), :-1]
        order = np.argsort(-push)
        seen = set()
        for idx in order[:8]:
            if push[idx] <= 0:
                break
            name = FEATURE_NAMES[idx].split("=")[0]
            text = READABLE.get(name, name.replace("_", " "))
            if text not in seen:
                seen.add(text)
                signals.append(text)
            if len(signals) == 3:
                break
    except Exception:  # explanations are a nice-to-have
        logger.debug("contribution explanation failed", exc_info=True)

    return {
        "probabilities": {k: round(v, 4) for k, v in p.items()},
        "raw_probabilities": dict(zip(labels, [round(v, 4) for v in raw])),
        "label": label,
        "tier": TIER_BY_LABEL[label],
        "risk_score": int(round(min(max(risk, 0.0), 100.0))),
        "top_signals": signals,
        "model_version": meta.get("model_version", "unknown"),
    }


def score_session(session):
    """Score and upsert MlScore for a FYP1 TrackingSession. Caller commits."""
    if not current_app.config.get("ML_ENABLED", True) or session is None or session.id is None:
        return None
    try:
        nested = db.session.begin_nested()  # a scoring failure must not roll back FYP1 work
    except Exception:
        nested = None
    try:
        behavior = SessionBehavior.query.filter_by(session_id=session.id).first()
        rec = build_record(session, behavior, ip_history(session))
        result = predict_record(rec)
        if result is None:
            if nested is not None:
                nested.commit()
            return None
        row = MlScore.query.filter_by(session_id=session.id).first()
        if row is None:
            row = MlScore(user_id=session.user_id, session_id=session.id)
            db.session.add(row)
        row.risk_score = result["risk_score"]
        row.tier = result["tier"]
        row.predicted_label = result["label"]
        row.probabilities = json.dumps(result["probabilities"])
        row.top_signals = json.dumps(result["top_signals"])
        row.model_version = result["model_version"]
        row.scored_at = datetime.now(timezone.utc)
        db.session.flush()
        if nested is not None:
            nested.commit()
        return row
    except Exception:
        logger.exception("ML scoring failed for session %s", getattr(session, "id", None))
        if nested is not None:
            try:
                nested.rollback()
            except Exception:
                pass
        return None
