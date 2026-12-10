"""Separate External Benchmark ML pipeline using real-world Numenta Anomaly Benchmark (NAB) data."""

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time
from typing import Any

from websentinel.config import ROOT_DIR

BENCHMARK_MODEL_ID = "EXTERNAL_BENCHMARK_MODEL"
BENCHMARK_LABEL = (
    "Trained on public NAB real-world operational time-series data. "
    "This is a benchmark demonstration model, not a model trained on WebSentinel website telemetry."
)

NAB_DIR = ROOT_DIR / "data" / "external" / "nab"
NAB_CSV = NAB_DIR / "elb_request_count_8c0756.csv"
NAB_WINDOWS = NAB_DIR / "combined_windows.json"
NAB_MANIFEST = NAB_DIR / "manifest.json"
NAB_KEY = "realAWSCloudwatch/elb_request_count_8c0756.csv"

BENCHMARK_FEATURES = [
    "value",
    "rolling_mean_12",
    "rolling_std_12",
    "zscore_12",
    "diff_1",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
]


def _build_nab_features(df: Any) -> Any:
    """Build strictly causal time-series features from NAB timestamp and value."""
    import numpy as np

    out = df.copy()
    out["rolling_mean_12"] = out["value"].rolling(12, min_periods=1).mean()
    out["rolling_std_12"] = out["value"].rolling(12, min_periods=2).std().fillna(0.0)
    std_safe = out["rolling_std_12"].replace(0.0, np.nan)
    out["zscore_12"] = ((out["value"] - out["rolling_mean_12"]) / std_safe).fillna(0.0)
    out["diff_1"] = out["value"].diff().fillna(0.0)

    hour = out["dt"].dt.hour + out["dt"].dt.minute / 60.0
    dow = out["dt"].dt.dayofweek
    out["hour_sin"] = np.sin(2.0 * math.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2.0 * math.pi * hour / 24.0)
    out["dow_sin"] = np.sin(2.0 * math.pi * dow / 7.0)
    out["dow_cos"] = np.cos(2.0 * math.pi * dow / 7.0)
    return out


def train_external_benchmark_model(
    nab_dir: Path | None = None,
    model_dir: Path | None = None,
) -> dict[str, Any]:
    """Train and evaluate Isolation Forest on real-world NAB AWS CloudWatch ELB data."""
    import joblib
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import IsolationForest
    from sklearn.impute import SimpleImputer
    from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import RobustScaler

    src_dir = nab_dir or NAB_DIR
    csv_path = src_dir / "elb_request_count_8c0756.csv"
    win_path = src_dir / "combined_windows.json"
    man_path = src_dir / "manifest.json"

    if not csv_path.exists() or not win_path.exists():
        return {"status": "dataset_missing", "message": f"NAB dataset files not found in {src_dir}"}

    t0 = time.perf_counter()
    df = pd.read_csv(csv_path)
    df["dt"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    missing_before = int(df[["dt", "value"]].isna().sum().sum())
    df = df.dropna(subset=["dt", "value"]).sort_values("dt").reset_index(drop=True)

    windows_map = json.loads(win_path.read_text(encoding="utf-8"))
    raw_windows = windows_map.get(NAB_KEY, [])
    parsed_windows = [
        (pd.Timestamp(w[0], tz="UTC"), pd.Timestamp(w[1], tz="UTC"))
        for w in raw_windows
    ]

    df["label"] = 0
    for start_w, end_w in parsed_windows:
        df.loc[(df["dt"] >= start_w) & (df["dt"] <= end_w), "label"] = 1

    feat_df = _build_nab_features(df)
    split_idx = int(len(feat_df) * 0.7)
    train_df = feat_df.iloc[:split_idx]
    holdout_df = feat_df.iloc[split_idx:]

    X_train = train_df[BENCHMARK_FEATURES]
    X_holdout = holdout_df[BENCHMARK_FEATURES]
    y_holdout = holdout_df["label"].to_numpy()

    pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", RobustScaler()),
            ("model", IsolationForest(contamination=0.05, random_state=42)),
        ]
    )
    pipeline.fit(X_train)

    raw_preds = pipeline.predict(X_holdout)
    y_pred = (raw_preds == -1).astype(int)
    scores = pipeline.decision_function(X_holdout)
    train_time_ms = round((time.perf_counter() - t0) * 1000, 1)

    tn, fp, fn, tp = [int(x) for x in confusion_matrix(y_holdout, y_pred, labels=[0, 1]).ravel()]
    prec = round(float(precision_score(y_holdout, y_pred, zero_division=0)), 4)
    rec = round(float(recall_score(y_holdout, y_pred, zero_division=0)), 4)
    f1 = round(float(f1_score(y_holdout, y_pred, zero_division=0)), 4)

    # Extract reproducible holdout anomaly predictions and downsampled time-series preview
    holdout_view = holdout_df.copy()
    holdout_view["pred"] = y_pred
    holdout_view["score"] = scores
    anoms_chron = holdout_view[holdout_view["pred"] == 1].sort_values("dt")
    holdout_predictions = [
        {
            "timestamp": str(r["timestamp"]),
            "value": float(r["value"]),
            "anomaly_score": round(float(r["score"]), 4),
            "predicted_anomaly": True,
            "within_nab_window": bool(r["label"] == 1),
        }
        for _, r in anoms_chron.iterrows()
    ]
    sample_detections = sorted(holdout_predictions, key=lambda x: x["anomaly_score"])[:15]

    step = max(1, len(feat_df) // 120)
    pred_lookup = {str(r["timestamp"]): round(float(r["score"]), 4) for _, r in anoms_chron.iterrows()}
    series_preview = [
        {
            "timestamp": str(r["timestamp"]),
            "value": float(r["value"]),
            "is_holdout": bool(idx >= split_idx),
            "within_nab_window": bool(r["label"] == 1),
            "predicted_anomaly": str(r["timestamp"]) in pred_lookup,
        }
        for idx, r in feat_df.iloc[::step].iterrows()
    ]

    version = datetime.now(timezone.utc).strftime("nab-if-%Y%m%dT%H%M%SZ")
    out_dir = model_dir or (ROOT_DIR / "models")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / "external_benchmark_nab.joblib"
    joblib.dump(pipeline, model_path)

    manifest = json.loads(man_path.read_text(encoding="utf-8")) if man_path.exists() else {}
    metadata = {
        "model_id": BENCHMARK_MODEL_ID,
        "status": "trained",
        "label": BENCHMARK_LABEL,
        "model_name": "IsolationForest (scikit-learn)",
        "model_version": version,
        "model_path": str(model_path),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "training_time_ms": train_time_ms,
        "dataset": {
            "name": manifest.get("dataset_name", "NAB realAWSCloudwatch elb_request_count_8c0756"),
            "official_source": manifest.get("official_source", "https://github.com/numenta/NAB"),
            "file": NAB_KEY,
            "metric_name": "elb_request_count",
            "total_records": int(len(feat_df)),
            "missing_values_found": missing_before,
            "date_range": {
                "start": str(feat_df["timestamp"].iloc[0]),
                "end": str(feat_df["timestamp"].iloc[-1]),
            },
            "sha256": (manifest.get("sha256") or {}).get("elb_request_count_8c0756.csv"),
        },
        "split": {
            "strategy": "chronological_70_30",
            "train_samples": int(len(train_df)),
            "holdout_samples": int(len(holdout_df)),
            "holdout_positive_labels": int(y_holdout.sum()),
        },
        "evaluation": {
            "precision": prec,
            "recall": rec,
            "f1": f1,
            "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
            "holdout_predicted_anomalies": int(y_pred.sum()),
            "holdout_score_mean": round(float(np.mean(scores)), 4),
        },
        "limitations": (
            "Experimental benchmark model with modest recall and F1 performance. "
            "NAB labels entire ~16.6-hour anomaly windows as positive even when only a subset of 5-minute "
            "points are sharp spikes, which depresses point-level recall. Additionally, AWS ELB request count "
            "is not WebSentinel HTTP/DNS/TLS latency and does not predict WebSentinel website outages."
        ),
        "series_preview": series_preview,
        "holdout_predictions": holdout_predictions,
        "sample_detections": sample_detections,
    }
    (out_dir / "external_benchmark_nab.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata


def get_external_benchmark_status(model_dir: Path | None = None) -> dict[str, Any]:
    """Return persisted metadata for EXTERNAL_BENCHMARK_MODEL, or not_trained status."""
    out_dir = model_dir or (ROOT_DIR / "models")
    meta_path = out_dir / "external_benchmark_nab.json"
    if not meta_path.exists():
        return {
            "model_id": BENCHMARK_MODEL_ID,
            "status": "not_trained",
            "label": BENCHMARK_LABEL,
        }
    return json.loads(meta_path.read_text(encoding="utf-8"))
