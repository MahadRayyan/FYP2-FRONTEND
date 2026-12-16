"""
Load the labelled session dataset and turn it into model matrices using the
SAME feature code the live back end uses (app/ml/features.py).

Run from the backend/ folder:  python -m ml.dataset --data <parquet>
"""
import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.ml.features import FEATURE_NAMES, vectorize  # noqa: E402
from ml.aggregates import ip_history  # noqa: E402

# Columns the model must never see (DATASHEET.md §5, Design.md §3.3).
NON_FEATURE_COLUMNS = {
    "label", "label_source", "honeypot_triggered", "heuristic_flags",
    "heuristic_flag_count", "sim_actor_type", "data_origin", "session_id",
    "session_key", "ip", "honeypot_present",
}

LABELS = ["legit", "suspicious", "probable_bot", "bot"]

DATACENTER_MASK_RATE = 0.30  # see build_matrix docstring
MASK_SEED = 20261215


def load(path):
    df = pd.read_parquet(path)
    df = df.sort_values("collected_at", kind="stable").reset_index(drop=True)
    return df


def build_matrix(df, mask_datacenter=True):
    """
    Returns X (float32, NaN = missing) built row by row with vectorize().

    mask_datacenter: the live back end can only recognise datacenter IPs that
    are on a published cloud-range list (ip_intel.py), so some real
    datacenter traffic will show up as "unknown". To make the model robust to
    that, 30% of datacenter rows have ip_type hidden before vectorising
    (deterministic seed). Applied identically to train/val/test.
    """
    cols = [c for c in df.columns if c not in NON_FEATURE_COLUMNS]
    sub = pd.concat([df[cols], ip_history(df)], axis=1)
    if mask_datacenter:
        rng = np.random.default_rng(MASK_SEED)
        mask = (sub["ip_type"] == "datacenter").to_numpy() & (rng.random(len(sub)) < DATACENTER_MASK_RATE)
        sub.loc[mask, "ip_type"] = None
    sub = sub.astype(object).where(pd.notna(sub), None)
    t0 = time.time()
    X = np.array([vectorize(r) for r in sub.to_dict("records")], dtype=np.float32)
    print(f"vectorised {len(X):,} rows x {X.shape[1]} features in {time.time()-t0:.0f}s")
    return X


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="ml/cache/features.npz")
    args = ap.parse_args()
    df = load(args.data)
    X = build_matrix(df)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    meta = df[["collected_at", "store_id", "label", "label_source", "sim_actor_type",
               "heuristic_flags", "heuristic_flag_count", "click_count", "page_count",
               "event_span_sec", "ip", "data_origin"]].copy()
    meta.to_parquet(args.out.replace(".npz", "_meta.parquet"))
    np.savez_compressed(args.out, X=X, feature_names=np.array(FEATURE_NAMES))
    print("saved", args.out)


if __name__ == "__main__":
    main()
