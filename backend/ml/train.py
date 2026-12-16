"""
FYP2 Phase 3 — model training and evaluation.

    cd backend
    python -m ml.train --data <path to labelled parquet>

What it does (every step is written to ml/results/):
  1. Builds features with the SAME code the live back end uses
     (app/ml/features.py + ml/aggregates.py).
  2. Splits by TIME, never at random (DATASHEET.md §5): train = Jun–Sep,
     validation = Oct (all tuning / threshold choices), test = Nov (touched
     once, for the reported numbers).
  3. Trains three comparators and the model:
       * FYP1 rule-based heuristic (app/services/scoring.py thresholds),
       * Design.md §2 weak-labelling rubric (diagnostic only; circular),
       * logistic regression (classical baseline, Design.md §3.1),
       * XGBoost (gradient-boosted trees), small grid tuned on validation.
  4. Evaluates per Rules.md #7: honeypot-confirmed subset FIRST, then the
     weak labels, then (synthetic data only) the simulation's true actor.
  5. Saves the chosen model to app/ml/artifacts/ for the Flask back end.

The dataset used today is SYNTHETIC (data_origin == "synthetic"); every
number this script produces is a synthetic-data result and is labelled so.
"""
import argparse
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix,
                             f1_score, precision_recall_fscore_support, roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.ml.features import FEATURE_NAMES, FEATURE_VERSION  # noqa: E402
from ml.dataset import LABELS, build_matrix, load  # noqa: E402

# Class shares in the natural (un-balanced) version of the synthetic data —
# used to translate balanced-test rates into realistic precision, and by the
# live scorer to correct the balanced model's probabilities (prior shift).
NATURAL_PRIORS = {"legit": 0.7439, "suspicious": 0.1990, "probable_bot": 0.0303, "bot": 0.0268}

# Reproducibility (same data + same pinned libraries -> identical model and
# identical numbers on every run): one global seed, a fixed thread count
# (floating-point sums inside XGBoost can differ with a different number of
# threads), deterministic splits, and the dataset's SHA-256 recorded.
SEED = 20261215
DEFAULT_THREADS = 4
# SHA-256 of adshield_synthetic_sessions_balanced_1000k_seed20261215.parquet
EXPECTED_DATA_SHA256 = "b29072ebead6637af09f7d769ae908cb5c9541557f20be1b874d662c136e0300"

TRAIN_END = "2026-10-01"
VAL_END = "2026-11-01"

XGB_GRID = [
    {"max_depth": 6, "learning_rate": 0.08, "min_child_weight": 1},
    {"max_depth": 8, "learning_rate": 0.08, "min_child_weight": 1},
    {"max_depth": 10, "learning_rate": 0.05, "min_child_weight": 5},
]


# --------------------------------------------------------------------------
# Baselines
# --------------------------------------------------------------------------

def fyp1_heuristic_flag(meta):
    """FYP1 scoring.py on a whole session: suspicious if >8 clicks, or >5
    pageviews within 10 s. FYP1 has no server-log capture, so sessions with
    no tracker data (click_count missing) are never flagged."""
    clicks = pd.to_numeric(meta["click_count"], errors="coerce")
    pages = pd.to_numeric(meta["page_count"], errors="coerce")
    span = pd.to_numeric(meta["event_span_sec"], errors="coerce")
    flag = (clicks > 8) | ((pages > 5) & (span <= 10))
    return flag.fillna(False).to_numpy()


def rubric_flag_count(meta):
    return pd.to_numeric(meta["heuristic_flag_count"], errors="coerce").fillna(0).to_numpy()


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

def risk_from_proba(p):
    """0..1 risk used for ranking: P(bot)+P(probable_bot)+0.5*P(suspicious)."""
    return p[:, 3] + p[:, 2] + 0.5 * p[:, 1]


def honeypot_metrics(y, flag_any, flag_high, risk, prob_rates_by_class=None):
    """Rules.md #7 primary metrics. y: 4-class ints; honeypot bot == 3."""
    hp = y == 3
    legit = y == 0
    out = {
        "n_honeypot_bots": int(hp.sum()),
        "detection_rate_any_flag": float(flag_any[hp].mean()),
        "detection_rate_high": float(flag_high[hp].mean()),
        "false_flag_rate_on_legit_any": float(flag_any[legit].mean()),
        "false_flag_rate_on_legit_high": float(flag_high[legit].mean()),
    }
    # Clean subset: the two most trustworthy label groups only.
    clean = hp | legit
    out["clean_subset_accuracy_any_flag"] = float(accuracy_score(hp[clean], flag_any[clean]))
    out["clean_subset_balanced_accuracy_any_flag"] = float(
        (out["detection_rate_any_flag"] + 1 - out["false_flag_rate_on_legit_any"]) / 2)
    if risk is not None:
        # Ranking quality on the two most trustworthy groups (honeypot bots
        # vs sessions with zero heuristic flags), and against every other row.
        out["roc_auc_clean_subset"] = float(roc_auc_score(hp[clean], risk[clean]))
        out["pr_auc_clean_subset"] = float(average_precision_score(hp[clean], risk[clean]))
        out["roc_auc_vs_all_other_rows"] = float(roc_auc_score(hp, risk))
    # Precision at a realistic base rate: re-weight each class's high-flag
    # rate by its natural share (the balanced test has 25% honeypot bots,
    # real traffic far fewer). "Bot-like" = honeypot bot or probable bot.
    rates = {k: float(flag_high[y == i].mean()) for i, k in enumerate(LABELS)}
    denom = sum(NATURAL_PRIORS[k] * rates[k] for k in LABELS)
    out["high_flag_rate_by_weak_label"] = rates
    out["precision_high_vs_botlike_at_natural_rate"] = (
        float((NATURAL_PRIORS["bot"] * rates["bot"] + NATURAL_PRIORS["probable_bot"] * rates["probable_bot"]) / denom)
        if denom else None)
    return out


def weak_label_metrics(y, pred):
    p, r, f, s = precision_recall_fscore_support(y, pred, labels=range(4), average=None, zero_division=0)
    yb, pb = y >= 2, pred >= 2
    return {
        "accuracy_4class": float(accuracy_score(y, pred)),
        "macro_f1_4class": float(f1_score(y, pred, average="macro")),
        "accuracy_3tier": float(accuracy_score(np.minimum(y, 2), np.minimum(pred, 2))),
        "accuracy_fraud_vs_genuine": float(accuracy_score(yb, pb)),
        "f1_fraud_vs_genuine": float(f1_score(yb, pb)),
        "per_class": {LABELS[i]: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]),
                                  "support": int(s[i])} for i in range(4)},
        "confusion_matrix": confusion_matrix(y, pred, labels=range(4)).tolist(),
    }


def synthetic_truth_metrics(actor, label, flag_any, flag_high):
    """Only possible because the data is simulated: sim_actor_type is the
    true generator. Never available for real data."""
    nonhuman = actor != "human"
    missed_by_honeypot = nonhuman & (label != "bot")
    per_actor = {}
    for a in sorted(set(actor)):
        m = actor == a
        per_actor[a] = {"n": int(m.sum()), "flag_any": float(flag_any[m].mean()), "flag_high": float(flag_high[m].mean())}
    return {
        "recall_nonhuman_any": float(flag_any[nonhuman].mean()),
        "recall_nonhuman_high": float(flag_high[nonhuman].mean()),
        "recall_bots_missed_by_honeypot_any": float(flag_any[missed_by_honeypot].mean()),
        "recall_bots_missed_by_honeypot_high": float(flag_high[missed_by_honeypot].mean()),
        "false_flag_rate_true_humans_any": float(flag_any[actor == "human"].mean()),
        "false_flag_rate_true_humans_high": float(flag_high[actor == "human"].mean()),
        "accuracy_vs_true_actor_any": float(accuracy_score(nonhuman, flag_any)),
        "per_actor": per_actor,
    }


def evaluate_proba(name, p, y, meta):
    pred = p.argmax(1)
    flag_any, flag_high = pred >= 1, pred >= 2
    return {
        "model": name,
        "honeypot": honeypot_metrics(y, flag_any, flag_high, risk_from_proba(p)),
        "weak_labels": weak_label_metrics(y, pred),
        "synthetic_truth": synthetic_truth_metrics(meta["sim_actor_type"].to_numpy(), meta["label"].to_numpy(),
                                                   flag_any, flag_high),
    }


def evaluate_rule(name, flag_any, flag_high, y, meta, weak=True):
    pred = np.where(flag_high, 2, np.where(flag_any, 1, 0))
    out = {
        "model": name,
        "honeypot": honeypot_metrics(y, flag_any, flag_high, None),
        "synthetic_truth": synthetic_truth_metrics(meta["sim_actor_type"].to_numpy(), meta["label"].to_numpy(),
                                                   flag_any, flag_high),
    }
    if weak:
        out["weak_labels"] = weak_label_metrics(y, pred)
    return out


# --------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------

def train_logreg(X, y):
    model = make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True),
        StandardScaler(),
        LogisticRegression(max_iter=300, random_state=SEED),
    )
    model.fit(X, y)
    return model


def train_xgb(Xtr, ytr, Xva, yva, params, n_jobs):
    clf = xgb.XGBClassifier(
        n_estimators=3000, tree_method="hist", subsample=0.8, colsample_bytree=0.8,
        early_stopping_rounds=50, n_jobs=n_jobs, eval_metric="mlogloss", random_state=SEED, seed=SEED, **params,
    )
    clf.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
    return clf


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--results", default="ml/results")
    ap.add_argument("--artifacts", default="app/ml/artifacts")
    ap.add_argument("--n-jobs", type=int, default=DEFAULT_THREADS,
                    help="keep the default for results identical to the reported ones")
    ap.add_argument("--skip-diagnostics", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.results, exist_ok=True)
    os.makedirs(args.artifacts, exist_ok=True)
    t_start = time.time()
    random.seed(SEED)
    np.random.seed(SEED)

    data_sha = sha256_file(args.data)
    print("dataset sha256:", data_sha)
    if data_sha != EXPECTED_DATA_SHA256:
        # Not an error (new real data should be usable), but the numbers will
        # not match the report, so say so loudly.
        print("WARNING: this is not the dataset the shipped model and the report were built from; "
              "results will differ from metrics.json in the repository.")
    df = load(args.data)
    origin = sorted(df["data_origin"].unique().tolist())
    print("data_origin:", origin, "rows:", len(df))
    X = build_matrix(df)
    y = df["label"].map({k: i for i, k in enumerate(LABELS)}).to_numpy()
    t = df["collected_at"]
    tr = (t < TRAIN_END).to_numpy()
    va = ((t >= TRAIN_END) & (t < VAL_END)).to_numpy()
    te = (t >= VAL_END).to_numpy()
    split_info = {k: {"rows": int(m.sum()), "label_counts": df.loc[m, "label"].value_counts().to_dict()}
                  for k, m in (("train", tr), ("validation", va), ("test", te))}
    print(json.dumps(split_info, indent=1))
    meta_te = df.loc[te].reset_index(drop=True)
    meta_va = df.loc[va].reset_index(drop=True)

    results = {"data_origin": origin, "rows": len(df), "dataset_sha256": data_sha,
               "reproducibility": {"seed": SEED, "n_jobs": args.n_jobs, "xgboost": xgb.__version__,
                                   "numpy": np.__version__, "pandas": pd.__version__,
                                   "scikit_learn": __import__("sklearn").__version__},
               "split": split_info,
               "split_rule": f"time: train < {TRAIN_END} <= validation < {VAL_END} <= test",
               "feature_version": FEATURE_VERSION, "n_features": len(FEATURE_NAMES), "models": {}}

    # --- baselines -------------------------------------------------------
    f1_te = fyp1_heuristic_flag(meta_te)
    results["models"]["fyp1_heuristic"] = evaluate_rule("FYP1 rule-based heuristic", f1_te, f1_te, y[te], meta_te)
    rc = rubric_flag_count(meta_te)
    results["models"]["design_rubric"] = evaluate_rule(
        "Design.md §2 weak-label rubric (circular; diagnostic)", rc >= 1, rc >= 3, y[te], meta_te, weak=False)

    # --- logistic regression ----------------------------------------------
    t0 = time.time()
    lr = train_logreg(X[tr], y[tr])
    results["models"]["logistic_regression"] = evaluate_proba("Logistic regression", lr.predict_proba(X[te]), y[te], meta_te)
    results["models"]["logistic_regression"]["train_seconds"] = round(time.time() - t0, 1)
    print("logreg done", round(time.time() - t0), "s")

    # --- XGBoost: grid tuned on validation only ----------------------------
    tuning = []
    best = None
    for params in XGB_GRID:
        t0 = time.time()
        clf = train_xgb(X[tr], y[tr], X[va], y[va], params, args.n_jobs)
        pv = clf.predict_proba(X[va])
        score = f1_score(y[va], pv.argmax(1), average="macro")
        row = {"params": params, "best_iteration": int(clf.best_iteration), "val_macro_f1": float(score),
               "val_accuracy_4class": float(accuracy_score(y[va], pv.argmax(1))),
               "val_honeypot_detection_any": float((pv.argmax(1)[y[va] == 3] >= 1).mean()),
               "seconds": round(time.time() - t0, 1)}
        tuning.append(row)
        print("xgb", row)
        if best is None or score > best[0]:
            best = (score, params, clf)
    results["xgb_tuning_on_validation"] = tuning
    _, best_params, model = best
    p_te = model.predict_proba(X[te])
    results["models"]["xgboost"] = evaluate_proba("XGBoost (chosen on validation)", p_te, y[te], meta_te)
    results["models"]["xgboost"]["params"] = best_params
    results["models"]["xgboost"]["n_trees"] = int(model.best_iteration) + 1
    # The deployed scorer corrects for the balanced training mix (prior shift
    # to natural class shares, app/ml/scorer.py). Evaluate that exact rule too.
    train_priors_arr = np.array([(y[tr] == i).mean() for i in range(4)])
    natural_arr = np.array([NATURAL_PRIORS[k] for k in LABELS])
    p_dep = p_te * (natural_arr / train_priors_arr)
    p_dep = p_dep / p_dep.sum(1, keepdims=True)
    results["models"]["xgboost_as_deployed"] = evaluate_proba(
        "XGBoost with prior-shift correction (as deployed)", p_dep, y[te], meta_te)
    results["test_predictions_sha256"] = hashlib.sha256(np.round(p_te, 6).tobytes()).hexdigest()

    gain = model.get_booster().get_score(importance_type="gain")
    importance = sorted(((FEATURE_NAMES[int(k[1:])], v) for k, v in gain.items()), key=lambda kv: -kv[1])
    total = sum(v for _, v in importance)
    results["feature_importance_gain"] = [{"feature": k, "share": v / total} for k, v in importance[:25]]

    # --- diagnostics (not used for model choice) ---------------------------
    if not args.skip_diagnostics:
        results["diagnostics"] = diagnostics(df, X, y, tr, va, te, best_params, args.n_jobs)

    # --- save artefact --------------------------------------------------------
    # UBJSON: XGBoost's compact binary format (about a third of the JSON size).
    model.get_booster().save_model(os.path.join(args.artifacts, "model.ubj"))
    train_priors = {k: float((y[tr] == i).mean()) for i, k in enumerate(LABELS)}
    artifact_meta = {
        "model_version": f"xgb-{FEATURE_VERSION}-{data_sha[:8]}-s{SEED}",
        "feature_version": FEATURE_VERSION,
        "feature_names": FEATURE_NAMES,
        "labels": LABELS,
        "train_priors": train_priors,
        "natural_priors": NATURAL_PRIORS,
        "data_origin": origin,
        "dataset_sha256": data_sha,
        "seed": SEED,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "params": best_params,
        "n_trees": int(model.best_iteration) + 1,
        "test_summary": {
            "honeypot_detection_rate_any_flag": results["models"]["xgboost"]["honeypot"]["detection_rate_any_flag"],
            "accuracy_4class": results["models"]["xgboost"]["weak_labels"]["accuracy_4class"],
            "accuracy_fraud_vs_genuine": results["models"]["xgboost"]["weak_labels"]["accuracy_fraud_vs_genuine"],
        },
        "note": "Trained on SYNTHETIC data (pipeline prototype). Retrain on real store data before relying on it.",
    }
    with open(os.path.join(args.artifacts, "model_meta.json"), "w") as fh:
        json.dump(artifact_meta, fh, indent=2)

    # validation-set predictions, for figures
    results["runtime_seconds"] = round(time.time() - t_start, 1)
    with open(os.path.join(args.results, "metrics.json"), "w") as fh:
        json.dump(results, fh, indent=2, default=float)
    np.savez_compressed(os.path.join(args.results, "test_predictions.npz"),
                        y=y[te], p_xgb=p_te, p_lr=lr.predict_proba(X[te]), fyp1=f1_te, rubric=rc,
                        actor=meta_te["sim_actor_type"].to_numpy())
    print("done in", results["runtime_seconds"], "s")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def diagnostics(df, X, y, tr, va, te, params, n_jobs):
    """Answers two questions for the report, without touching model choice:
    (a) What is the ceiling on 4-class weak-label accuracy? Re-train with the
        rubric's own flags leaked in as features (cheating on purpose). If
        even that model cannot reach a number, no honest model can.
    (b) Does the model generalise to stores it never saw? Leave 2 stores out.
    """
    out = {}
    flags = df["heuristic_flags"].fillna("").str.get_dummies(sep="|")
    flags = flags[[c for c in flags.columns if c]].to_numpy(dtype=np.float32)
    Xl = np.hstack([X, flags])
    clf = train_xgb(Xl[tr], y[tr], Xl[va], y[va], params, n_jobs)
    pred = clf.predict(Xl[te])
    out["ceiling_with_leaked_rubric_flags"] = {
        "accuracy_4class": float(accuracy_score(y[te], pred)),
        "accuracy_fraud_vs_genuine": float(accuracy_score(y[te] >= 2, pred >= 2)),
        "macro_f1_4class": float(f1_score(y[te], pred, average="macro")),
        "explanation": "Even with the labelling rule's own flags as inputs, the honeypot outcome "
                       "(bot vs probable_bot/suspicious) is not determined by behaviour, which caps 4-class accuracy.",
    }
    stores = df["store_id"].value_counts().index.tolist()
    held = [stores[2], stores[5]]  # two mid-sized stores, fixed choice
    hold = df["store_id"].isin(held).to_numpy()
    tr2 = (~hold) & (tr | va)
    rng = np.random.default_rng(SEED)
    inner_val = tr2 & (rng.random(len(df)) < 0.1)
    clf2 = train_xgb(X[tr2 & ~inner_val], y[tr2 & ~inner_val], X[inner_val], y[inner_val], params, n_jobs)
    m = hold & te
    p = clf2.predict_proba(X[m])
    pred = p.argmax(1)
    out["held_out_stores"] = {
        "stores": held, "rows": int(m.sum()),
        "accuracy_4class": float(accuracy_score(y[m], pred)),
        "accuracy_fraud_vs_genuine": float(accuracy_score(y[m] >= 2, pred >= 2)),
        "honeypot_detection_rate_any_flag": float((pred[y[m] == 3] >= 1).mean()),
        "false_flag_rate_on_legit_any": float((pred[y[m] == 0] >= 1).mean()),
    }
    return out


if __name__ == "__main__":
    main()
