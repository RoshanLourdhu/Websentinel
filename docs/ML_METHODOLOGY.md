# Machine Learning Methodology

> **Availability Note:** Machine learning capabilities (Isolation Forest, latency forecasting, the NAB benchmark model, and all `/api/v2/ml/*` API endpoints) remain implemented and active in the backend, but are not currently exposed as a standalone frontend UI page.

WebSentinel 2.0 maintains two strictly separated ML pipelines so benchmark demonstrations never masquerade as live website predictions.

## 1. WebSentinel Telemetry Models (`websentinel/ml.py`)

- **Isolation Forest Anomaly Detection** & **Rolling Linear Latency Forecasting**.
- **Readiness Gate**: Training is blocked (`status: "insufficient_data"`) until `sentinel.db` accumulates sufficient historical coverage (at least 7 distinct observation days and sufficient per-target samples).
- **Why Gated**: Training an anomaly detector on ~2 days of sparse telemetry would produce unstable baselines and misleading alerts.

## 2. External Benchmark Model (`websentinel/benchmark_ml.py`)

To demonstrate a real, end-to-end trained Isolation Forest pipeline with ground-truth evaluation without fabricating WebSentinel data, WebSentinel includes a separate **`EXTERNAL_BENCHMARK_MODEL`**:

- **Dataset**: Official Numenta Anomaly Benchmark (NAB) real-world AWS CloudWatch metric `realAWSCloudwatch/elb_request_count_8c0756.csv` (`4,032` rows, 5-minute intervals, `2014-04-10` to `2014-04-24`, `0` missing values). Artificial NAB datasets are excluded.
- **Causal Features (`BENCHMARK_FEATURES`)**: `value`, `rolling_mean_12`, `rolling_std_12`, `zscore_12`, `diff_1`, `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos`.
- **Preprocessing & Model**: `Pipeline([SimpleImputer(strategy="median"), RobustScaler(), IsolationForest(contamination=0.05, random_state=42)])`.
- **Validation**: Strict chronological 70/30 split (`2,822` training samples / `1,210` holdout samples, `201` positive holdout window labels) to prevent temporal leakage.
- **Metrics Reported**: Confusion matrix (`tn`, `fp`, `fn`, `tp`), precision, recall, F1 score, and top detected holdout anomalies.
- **Limitation**: NAB labels entire ~16.6-hour anomaly windows as positive even when only sharp spikes occur, which depresses point-level recall; AWS ELB request count does not predict WebSentinel website outages.
