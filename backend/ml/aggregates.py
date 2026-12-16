"""
Per-IP history features (offline version). For each session: statistics of
EARLIER sessions from the same IP on the same store in the previous 24 hours.
Strictly causal (closed="left"): a session never sees itself or the future.

The live equivalent is app/ml/history.py (SQL over the FYP1 `sessions` and
FYP2 `session_behavior` tables); tests/test_ml.py checks both agree.
"""
import numpy as np
import pandas as pd

AGG_COLUMNS = ["ip24_prior", "ip24_dur", "ip24_scr", "ip24_pg", "ip24_short"]
SHORT_SESSION_SEC = 5.0


def ip_history(df):
    """df must be sorted by collected_at. Returns a DataFrame aligned to df."""
    work = pd.DataFrame({
        "collected_at": df["collected_at"].values,
        "key": df["store_id"].astype(str).values + "|" + df["ip"].astype(str).values,
        "dur": pd.to_numeric(df["duration_sec"], errors="coerce").astype(float).values,
        "scr": pd.to_numeric(df["scroll_depth_pct"], errors="coerce").astype(float).values,
        "pg": pd.to_numeric(df["page_count"], errors="coerce").astype(float).values,
    })
    work["short"] = np.where(work["dur"].isna(), np.nan, (work["dur"] < SHORT_SESSION_SEC).astype(float))
    # rolling() keeps each group's rows in their original (time) order and
    # emits groups in first-seen order; `perm` maps results back to rows.
    perm = np.argsort(work.groupby("key", sort=False).ngroup().values, kind="stable")
    indexed = work.set_index("collected_at")
    grouped = indexed.groupby("key", sort=False)
    means = grouped[["dur", "scr", "pg", "short"]].rolling("24h", closed="left").mean()
    counts = grouped["pg"].rolling("24h", closed="left").count()
    out = pd.DataFrame(index=df.index)
    for col in ("dur", "scr", "pg", "short"):
        arr = np.empty(len(df))
        arr[perm] = means[col].values
        out[f"ip24_{col}"] = arr
    arr = np.empty(len(df))
    arr[perm] = counts.values
    out["ip24_prior"] = np.nan_to_num(arr, nan=0.0)
    return out[AGG_COLUMNS]
