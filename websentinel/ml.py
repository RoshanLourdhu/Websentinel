"""Machine learning pipelines: Isolation Forest anomaly detection & time-series forecasting."""

from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from typing import Any

from websentinel.config import ROOT_DIR
from websentinel.dataset import get_dataset_quality_and_readiness
from websentinel.storage import get_connection

FEATURE_COLUMNS = [
    "dns_ms",
    "tcp_ms",
    "tls_ms",
    "ttfb_ms",
    "total_ms",
    "response_bytes",
    "redirect_count",
    "rolling_ms_mean",
    "rolling_ms_std",
    "recent_failure_rate",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
]


def _load_checks_dataframe(db_path: Path, target_id: int | None = None) -> Any:
    """Load checks ordered chronologically for leak-free feature engineering."""
    import pandas as pd
    where = "WHERE target_id = ?" if target_id is not None else ""
    params = (target_id,) if target_id is not None else ()
    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT id, target_id, checked_at, is_up, dns_ms, tcp_ms, tls_ms, "
                f"ttfb_ms, total_ms, response_bytes, redirect_count "
                f"FROM checks {where} ORDER BY checked_at ASC, id ASC;",
                params,
            ).fetchall()
        ]
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["dt"] = pd.to_datetime(df["checked_at"], utc=True, errors="coerce")
    df = df.dropna(subset=["dt"]).sort_values(["target_id", "dt", "id"]).reset_index(drop=True)
    return df


def build_features(df: Any) -> Any:
    """Compute time-ordered per-target features without target_id as a predictive feature."""
    import numpy as np
    if df.empty:
        return df

    out = df.copy()
    # Mask failed-check latencies as NaN so latency baselines reflect successful checks only
    success_ms = out["total_ms"].where(out["is_up"] == 1)
    out["rolling_ms_mean"] = (
        success_ms.groupby(out["target_id"])
        .transform(lambda s: s.rolling(12, min_periods=1).mean())
    )
    out["rolling_ms_std"] = (
        success_ms.groupby(out["target_id"])
        .transform(lambda s: s.rolling(12, min_periods=2).std())
        .fillna(0.0)
    )
    out["recent_failure_rate"] = (
        (1.0 - out["is_up"].astype(float))
        .groupby(out["target_id"])
        .transform(lambda s: s.rolling(12, min_periods=1).mean())
    )

    hour = out["dt"].dt.hour + out["dt"].dt.minute / 60.0
    dow = out["dt"].dt.dayofweek
    out["hour_sin"] = np.sin(2.0 * math.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2.0 * math.pi * hour / 24.0)
    out["dow_sin"] = np.sin(2.0 * math.pi * dow / 7.0)
    out["dow_cos"] = np.cos(2.0 * math.pi * dow / 7.0)
    return out


def train_isolation_forest(
    db_path: Path,
    model_dir: Path | None = None,
) -> dict[str, Any]:
    """Train Isolation Forest with chronological train/holdout split if data is sufficient."""
    import joblib
    import numpy as np
    from sklearn.ensemble import IsolationForest
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import RobustScaler
    readiness = get_dataset_quality_and_readiness(db_path)
    if_gate = readiness["model_readiness"]["isolation_forest"]
    if not if_gate["ready"]:
        return {
            "status": "insufficient_data",
            "message": "Dataset does not meet minimum readiness requirements for Isolation Forest.",
            "readiness": if_gate,
        }

    df = build_features(_load_checks_dataframe(db_path))
    # Train anomaly baseline on successful checks sorted globally by time
    df_ok = df[df["is_up"] == 1].sort_values(["dt", "id"]).reset_index(drop=True)
    if len(df_ok) < 50:
        return {
            "status": "insufficient_data",
            "message": "Insufficient successful checks for Isolation Forest training.",
            "readiness": if_gate,
        }

    split_idx = int(len(df_ok) * 0.7)
    train_df = df_ok.iloc[:split_idx]
    holdout_df = df_ok.iloc[split_idx:]

    X_train = train_df[FEATURE_COLUMNS]
    X_holdout = holdout_df[FEATURE_COLUMNS]

    pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", RobustScaler()),
            ("model", IsolationForest(contamination=0.05, random_state=42)),
        ]
    )
    pipeline.fit(X_train)

    train_preds = pipeline.predict(X_train)
    holdout_preds = pipeline.predict(X_holdout)
    holdout_scores = pipeline.decision_function(X_holdout)

    version = datetime.now(timezone.utc).strftime("if-%Y%m%dT%H%M%SZ")
    out_dir = model_dir or (ROOT_DIR / "models")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / f"{version}.joblib"
    joblib.dump(pipeline, model_path)

    metadata = {
        "status": "trained",
        "model_name": "isolation_forest",
        "model_version": version,
        "model_path": str(model_path),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "features": FEATURE_COLUMNS,
        "evaluation": {
            "train_samples": len(train_df),
            "holdout_samples": len(holdout_df),
            "train_anomaly_rate_pct": round(float((train_preds == -1).mean() * 100.0), 2),
            "holdout_anomaly_rate_pct": round(float((holdout_preds == -1).mean() * 100.0), 2),
            "holdout_score_mean": round(float(np.mean(holdout_scores)), 4),
            "holdout_score_std": round(float(np.std(holdout_scores)), 4),
        },
    }
    (out_dir / "isolation_forest_latest.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata


def _explain_anomaly(row: Any) -> tuple[str, str]:
    """Generate human-readable anomaly severity and explanation."""
    import pandas as pd
    drivers: list[str] = []
    if pd.notna(row.get("total_ms")) and pd.notna(row.get("rolling_ms_mean")) and row["rolling_ms_mean"] > 0:
        ratio = float(row["total_ms"]) / float(row["rolling_ms_mean"])
        if ratio >= 1.5:
            drivers.append(f"total_ms ({row['total_ms']}ms) is {ratio:.1f}x rolling mean")
    if pd.notna(row.get("ttfb_ms")) and float(row["ttfb_ms"]) > 500:
        drivers.append(f"elevated TTFB ({row['ttfb_ms']}ms)")
    if pd.notna(row.get("dns_ms")) and float(row["dns_ms"]) > 150:
        drivers.append(f"elevated DNS ({row['dns_ms']}ms)")
    if pd.notna(row.get("recent_failure_rate")) and float(row["recent_failure_rate"]) > 0.1:
        drivers.append(f"recent failure rate {float(row['recent_failure_rate']) * 100:.0f}%")

    explanation = (
        "; ".join(drivers)
        if drivers
        else "Multivariate timing deviation from historical baseline (not a confirmed outage)."
    )
    severity = "high" if len(drivers) >= 2 else "medium"
    return severity, explanation


def predict_anomalies(
    db_path: Path,
    model_dir: Path | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Run Isolation Forest inference on recent checks using the persisted model."""
    import joblib
    import pandas as pd
    out_dir = model_dir or (ROOT_DIR / "models")
    meta_file = out_dir / "isolation_forest_latest.json"
    if not meta_file.exists():
        return {"status": "not_trained", "predictions": [], "model": None}

    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    model_path = Path(meta["model_path"])
    if not model_path.exists():
        return {"status": "not_trained", "predictions": [], "model": None}

    pipeline = joblib.load(model_path)
    df = build_features(_load_checks_dataframe(db_path))
    if df.empty:
        return {"status": "no_data", "predictions": [], "model": meta}

    recent = df.tail(limit).copy()
    X = recent[FEATURE_COLUMNS]
    preds = pipeline.predict(X)
    scores = pipeline.decision_function(X)

    now_iso = datetime.now(timezone.utc).isoformat()
    stored: list[dict[str, Any]] = []

    with get_connection(db_path) as conn:
        for idx, (_, row) in enumerate(recent.iterrows()):
            is_anom = 1 if int(preds[idx]) == -1 else 0
            score = round(float(scores[idx]), 4)
            sev, expl = _explain_anomaly(row) if is_anom else ("normal", "Within normal baseline.")
            inputs = {
                "total_ms": None if pd.isna(row["total_ms"]) else float(row["total_ms"]),
                "ttfb_ms": None if pd.isna(row["ttfb_ms"]) else float(row["ttfb_ms"]),
                "dns_ms": None if pd.isna(row["dns_ms"]) else float(row["dns_ms"]),
                "tcp_ms": None if pd.isna(row["tcp_ms"]) else float(row["tcp_ms"]),
                "tls_ms": None if pd.isna(row["tls_ms"]) else float(row["tls_ms"]),
            }
            conn.execute(
                "INSERT INTO model_predictions("
                "target_id, check_id, model_name, model_version, prediction_type, "
                "anomaly_score, is_anomaly, input_features_json, explanation, predicted_at"
                ") VALUES(?, ?, 'isolation_forest', ?, 'anomaly', ?, ?, ?, ?, ?);",
                (
                    int(row["target_id"]),
                    int(row["id"]),
                    meta["model_version"],
                    score,
                    is_anom,
                    json.dumps(inputs),
                    f"[{sev}] {expl}",
                    now_iso,
                ),
            )
            stored.append(
                {
                    "target_id": int(row["target_id"]),
                    "check_id": int(row["id"]),
                    "checked_at": row["checked_at"],
                    "anomaly_score": score,
                    "is_anomaly": bool(is_anom),
                    "severity": sev,
                    "explanation": expl,
                    "inputs": inputs,
                }
            )

    return {"status": "ok", "model": meta, "predictions": stored}


def get_recent_predictions(
    db_path: Path,
    target_id: int | None = None,
    anomalies_only: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Query stored model_predictions joined with target metadata."""
    clauses: list[str] = []
    params: list[object] = []
    if target_id is not None:
        clauses.append("p.target_id = ?")
        params.append(target_id)
    if anomalies_only:
        clauses.append("p.is_anomaly = 1")
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT p.*, t.name AS target_name, t.url AS target_url "
            f"FROM model_predictions p JOIN targets t ON t.id = p.target_id "
            f"{where} ORDER BY p.id DESC LIMIT ?;",
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_ml_status(db_path: Path, model_dir: Path | None = None) -> dict[str, Any]:
    """Return honest ML training, readiness, and prediction status."""
    readiness = get_dataset_quality_and_readiness(db_path)
    out_dir = model_dir or (ROOT_DIR / "models")
    meta_file = out_dir / "isolation_forest_latest.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else None

    with get_connection(db_path) as conn:
        pred_count = int(conn.execute("SELECT COUNT(*) FROM model_predictions;").fetchone()[0])
        anom_count = int(conn.execute("SELECT COUNT(*) FROM model_predictions WHERE is_anomaly = 1;").fetchone()[0])
        last_pred = conn.execute("SELECT MAX(predicted_at) FROM model_predictions;").fetchone()[0]

    if_ready = readiness["model_readiness"]["isolation_forest"]["ready"]
    if meta is not None:
        if_state = "training_completed"
        status_msg = "WebSentinel website-specific Isolation Forest model is trained."
    elif not if_ready:
        if_state = "insufficient_data"
        status_msg = "Insufficient WebSentinel telemetry. External benchmark model available separately."
    else:
        if_state = "not_trained"
        status_msg = "WebSentinel telemetry is ready for Isolation Forest training."

    return {
        "isolation_forest_state": if_state,
        "message": status_msg,
        "model": meta,
        "total_predictions": pred_count,
        "anomaly_count": anom_count,
        "last_prediction_at": last_pred,
        "readiness": readiness["model_readiness"],
        "dataset_summary": {
            "total_records": readiness["total_records"],
            "collection_period": readiness["collection_period"],
            "records_per_website": readiness["records_per_website"],
        },
        "supervised_incident_prediction": {
            "state": "disabled" if not readiness["model_readiness"]["random_forest"]["ready"] else "ready",
            "reason": "Requires >= 14 days of telemetry and >= 20 genuine labeled incidents.",
        },
        "limitations": (
            "Isolation Forest detects multivariate statistical deviations, not confirmed outages. "
            "Models are never trained on insufficient data."
        ),
    }


def forecast_target_latency(
    db_path: Path,
    target_id: int,
    horizon_steps: int = 6,
) -> dict[str, Any]:
    """Evaluate lag-regression vs. rolling-mean baseline and forecast future latency if data is sufficient."""
    import numpy as np
    from sklearn.linear_model import Ridge
    readiness = get_dataset_quality_and_readiness(db_path)
    fc_gate = readiness["model_readiness"]["forecasting"]
    if not fc_gate["ready"]:
        return {
            "status": "insufficient_data",
            "target_id": target_id,
            "message": "Insufficient historical data for reliable latency forecasting.",
            "readiness": fc_gate,
            "forecast": [],
        }

    df = _load_checks_dataframe(db_path, target_id=target_id)
    df_ok = df[(df["is_up"] == 1) & (df["total_ms"].notna())].copy()
    if len(df_ok) < 60:
        return {
            "status": "insufficient_data",
            "target_id": target_id,
            "message": "Target has fewer than 60 successful latency observations.",
            "readiness": fc_gate,
            "forecast": [],
        }

    # Build lag features (6 lags + cyclical hour)
    lags = 6
    series = df_ok["total_ms"].astype(float).reset_index(drop=True)
    dts = df_ok["dt"].reset_index(drop=True)

    X_rows = []
    y_rows = []
    baseline_preds = []
    for i in range(lags, len(series)):
        lag_vals = [float(series.iloc[i - k]) for k in range(1, lags + 1)]
        h = dts.iloc[i].hour + dts.iloc[i].minute / 60.0
        X_rows.append([*lag_vals, math.sin(2.0 * math.pi * h / 24.0), math.cos(2.0 * math.pi * h / 24.0)])
        y_rows.append(float(series.iloc[i]))
        baseline_preds.append(float(np.mean(lag_vals)))

    X = np.array(X_rows)
    y = np.array(y_rows)
    base = np.array(baseline_preds)

    split = int(len(X) * 0.8)
    X_train, X_test = X[:split], X[split:]
    y_train, y_test = y[:split], y[split:]
    base_test = base[split:]

    model = Ridge(alpha=1.0)
    model.fit(X_train, y_train)
    y_pred = np.maximum(0.0, model.predict(X_test))

    residuals = y_test - y_pred
    mae = round(float(np.mean(np.abs(residuals))), 2)
    rmse = round(float(np.sqrt(np.mean(residuals ** 2))), 2)
    nonzero = y_test > 0
    mape = round(float(np.mean(np.abs(residuals[nonzero] / y_test[nonzero])) * 100.0), 2) if nonzero.any() else None

    base_mae = round(float(np.mean(np.abs(y_test - base_test))), 2)
    base_rmse = round(float(np.sqrt(np.mean((y_test - base_test) ** 2))), 2)
    resid_std = float(np.std(residuals)) if len(residuals) > 1 else 0.0

    # Iterative multi-step forecast
    last_dt = dts.iloc[-1].to_pydatetime()
    window = [float(series.iloc[-k]) for k in range(1, lags + 1)]
    forecast: list[dict[str, Any]] = []
    for step in range(1, horizon_steps + 1):
        fut_dt = last_dt + timedelta(minutes=5 * step)
        h = fut_dt.hour + fut_dt.minute / 60.0
        feat = np.array([[*window, math.sin(2.0 * math.pi * h / 24.0), math.cos(2.0 * math.pi * h / 24.0)]])
        pred_ms = round(max(0.0, float(model.predict(feat)[0])), 1)
        forecast.append(
            {
                "step": step,
                "timestamp": fut_dt.isoformat(),
                "predicted_ms": pred_ms,
                "lower_ms": round(max(0.0, pred_ms - 1.96 * resid_std), 1),
                "upper_ms": round(pred_ms + 1.96 * resid_std, 1),
            }
        )
        window = [pred_ms, *window[:-1]]

    return {
        "status": "ok",
        "target_id": target_id,
        "model_name": "ridge_lag_forecaster",
        "evaluation": {
            "test_samples": len(y_test),
            "mae_ms": mae,
            "rmse_ms": rmse,
            "mape_pct": mape,
            "baseline_mae_ms": base_mae,
            "baseline_rmse_ms": base_rmse,
        },
        "forecast": forecast,
    }
