# WebSentinel 2.0 — ML Anomaly Detection & Forecasting Documentation

## 1. Isolation Forest Anomaly Detection (`websentinel/ml.py`)
- **Purpose:** Unsupervised multivariate anomaly detection across decomposed timings and rolling baselines.
- **Features (`FEATURE_COLUMNS`):** `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `response_bytes`, `redirect_count`, `rolling_ms_mean`, `rolling_ms_std`, `recent_failure_rate`, `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos`. (`target_id` is excluded from model features.)
- **Leak-Free Training:** Chronological 70% train / 30% holdout split. `SimpleImputer(strategy="median")` and `RobustScaler()` are fit only on the training split inside `sklearn.pipeline.Pipeline`.
- **Persistence:** Saved via `joblib` under `models/if-<timestamp>.joblib` with metadata in `models/isolation_forest_latest.json`.
- **Limitation:** Statistical anomalies indicate deviations from baseline, not confirmed outages or root causes. Training is blocked (`status: "insufficient_data"`) until dataset readiness gates are met.

## 2. Time-Series Latency Forecasting (`forecast_target_latency`)
- **Model:** `Ridge` lag-feature regression (6 lags + cyclical hour) compared against a 6-step rolling-mean baseline on a chronological 80%/20% split.
- **Metrics:** Holdout `MAE`, `RMSE`, `MAPE` (on non-zero values), and `95%` prediction intervals from holdout residual standard deviation.
- **Gate:** Returns `status: "insufficient_data"` without fabricating predictions until `>= 14` days and `>= 300` successful samples are collected.
