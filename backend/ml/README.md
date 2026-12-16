# AdShield FYP2 model training

This folder trains the session-level fraud classifier that the backend
serves as the "ML risk score". The app itself never trains: it loads the
saved artifact in `app/ml/artifacts/` (see "Reproducibility" below).

## Data

`adshield_synthetic_sessions_balanced_1000k_seed20261215.parquet`: 1,000,000
**synthetic** sessions (250,000 per label), generated because no real store
data was available (Phase 0 outreach had not produced a dataset). Every row
carries `data_origin = "synthetic"`, IPs come from reserved documentation
ranges, and the generator and its assumptions are described in the dataset's
own DATASHEET.md. Results on this data show the pipeline works and how the
model behaves on the simulated threat model; they are **not** evidence of
performance on real store traffic.

Labels follow Design.md §2 (weak supervision):

| label | source | trust |
|---|---|---|
| `bot` | FYP1 honeypot hit | ground truth |
| `probable_bot`, `suspicious` | heuristic rubric (flag count) | inferred |
| `legit` | no rubric flags, no honeypot hit | inferred |

Never used as features: `label`, `label_source`, `honeypot_triggered`,
`heuristic_flags`, `heuristic_flag_count`, `sim_actor_type`, ids, and
`honeypot_present` (in the balanced file it is a shortcut for "bot", so a
model using it would learn the sampling, not behaviour).

## Run

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements-ml.txt
python -m ml.train --data /path/to/adshield_synthetic_sessions_balanced_1000k_seed20261215.parquet
```

About 17 minutes on 4 CPU cores and 6 GB RAM. Add `--skip-diagnostics` to
skip the ceiling and held-out-store checks (about 6 minutes faster).

Outputs:

- `app/ml/artifacts/model.ubj`, `model_meta.json`: what the backend loads.
- `ml/results/metrics.json`: every number in the report.
- `ml/results/test_predictions.npz`: test-set probabilities, so figures and
  checks can be recomputed without retraining.
- `python -m ml.figures` then draws the report figures into `ml/results/figures/`.

## Method

1. Features: `app/ml/features.py` (`vectorize`), the **same function** the
   live backend uses, so training and serving cannot drift apart. 69
   features: behaviour (timing, scroll, pointer, clicks), device/browser,
   traffic source, IP intelligence (datacenter range), and causal per-IP
   history over the previous 24 hours (`ml/aggregates.py`, mirrored in SQL by
   `app/ml/history.py` and tested for agreement).
2. Split by time: train before 2026-10-01, validation October, test November.
   A second check holds out two whole stores.
3. Models: FYP1 heuristic (baseline), logistic regression (baseline), and
   XGBoost; three XGBoost settings are compared on the **validation** month
   and the best is refitted with early stopping. The test month is only read
   once, for the final numbers.
4. Evaluation honeypot-first: what share of honeypot-confirmed bots the
   model flags, and how often it flags sessions with no heuristic flags at
   all. Weak-label metrics (4-class accuracy, macro-F1) are reported second,
   because those labels are themselves estimates.
5. Serving: the model is trained on balanced classes, so the backend
   rescales its probabilities to the natural class shares (prior-shift
   correction) before choosing a tier. `metrics.json → xgboost_as_deployed`
   reports the model exactly as the backend runs it.

## Reproducibility

Running the command twice gives the same model and the same numbers
because:

- one seed (`SEED = 20261215`) for Python, NumPy, scikit-learn and XGBoost;
- a fixed thread count (`--n-jobs 4`); XGBoost's sums can differ in the last
  bits with a different thread count, so keep the default;
- time-based splits (no random shuffling);
- pinned library versions in `requirements.txt` / `requirements-ml.txt` and
  Python 3.13 (`.python-version`);
- the dataset's SHA-256 is checked against `EXPECTED_DATA_SHA256`, so a
  different file is noticed instead of silently giving different numbers;
- `metrics.json` records `test_predictions_sha256`; two runs that agree on it
  produced identical predictions for every test session.

The backend loads the saved artifact and never retrains on start-up, so the
deployed accuracy is the same on every restart. The evidence of two
independent runs is in `docs/evidence/reproducibility.txt`.
