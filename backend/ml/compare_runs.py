"""Compare two training runs to prove they are identical.

    python -m ml.compare_runs RESULTS_A ARTIFACTS_A RESULTS_B ARTIFACTS_B [--out docs/evidence/reproducibility]
"""
import argparse
import hashlib
import json
import os


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


VOLATILE = {"runtime_seconds", "seconds", "train_seconds"}  # wall-clock timings only


def strip_volatile(m):
    if isinstance(m, dict):
        return {k: strip_volatile(v) for k, v in m.items() if k not in VOLATILE}
    if isinstance(m, list):
        return [strip_volatile(v) for v in m]
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results_a"); ap.add_argument("artifacts_a")
    ap.add_argument("results_b"); ap.add_argument("artifacts_b")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    ma = json.load(open(os.path.join(a.results_a, "metrics.json")))
    mb = json.load(open(os.path.join(a.results_b, "metrics.json")))
    meta_a = json.load(open(os.path.join(a.artifacts_a, "model_meta.json")))
    meta_b = json.load(open(os.path.join(a.artifacts_b, "model_meta.json")))
    same_metrics = strip_volatile(ma) == strip_volatile(mb)
    model_a, model_b = sha(os.path.join(a.artifacts_a, "model.ubj")), sha(os.path.join(a.artifacts_b, "model.ubj"))
    report = {
        "dataset_sha256": ma["dataset_sha256"],
        "same_dataset": ma["dataset_sha256"] == mb["dataset_sha256"],
        "run1_predictions_sha256": ma["test_predictions_sha256"],
        "run2_predictions_sha256": mb["test_predictions_sha256"],
        "identical_predictions": ma["test_predictions_sha256"] == mb["test_predictions_sha256"],
        "identical_metrics_excluding_timings": same_metrics,
        "run1_model_sha256": model_a, "run2_model_sha256": model_b,
        "identical_model_file": model_a == model_b,
        "model_version": meta_a["model_version"],
        "same_model_version": meta_a["model_version"] == meta_b["model_version"],
        "headline": {
            "honeypot_detection_run1": ma["models"]["xgboost"]["honeypot"]["detection_rate_any_flag"],
            "honeypot_detection_run2": mb["models"]["xgboost"]["honeypot"]["detection_rate_any_flag"],
            "accuracy_4class_run1": ma["models"]["xgboost"]["weak_labels"]["accuracy_4class"],
            "accuracy_4class_run2": mb["models"]["xgboost"]["weak_labels"]["accuracy_4class"],
        },
        "reproducibility_settings": ma.get("reproducibility"),
    }
    report["identical"] = all(report[k] for k in ("same_dataset", "identical_predictions",
                                                  "identical_metrics_excluding_timings", "same_model_version"))
    text = json.dumps(report, indent=2)
    print(text)
    if a.out:
        with open(a.out + ".json", "w") as fh:
            fh.write(text)
    return 0 if report["identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
