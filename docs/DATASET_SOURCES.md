# Dataset Sources & Licensing

## 1. Primary Dataset: WebSentinel Live Telemetry
- **Source**: Self-collected in `sentinel.db` (`checks`, `target_assessments`, `incidents`, `alerts`).
- **Scope**: Real HTTP/HTTPS availability, DNS/TCP/TLS/TTFB/total latency, SSL certificate metadata, and security headers for registered targets.

## 2. External ML Benchmark: Numenta Anomaly Benchmark (NAB)
- **Official Source**: https://github.com/numenta/NAB
- **Selected File**: `realAWSCloudwatch/elb_request_count_8c0756.csv` + `combined_windows.json`
- **Local Path**: `data/external/nab/` (with `manifest.json` and `NAB_LICENSE.md`)
- **SHA-256 (`elb_request_count_8c0756.csv`)**: `74c26574a01ca9fb89dddb5021e2e13c3a93eb25dc640438a9acb1ceb00f1021`
- **License**: AGPLv3 (see `data/external/nab/NAB_LICENSE.md`).

## 3. Optional External Intelligence Adapters (`websentinel/external.py`)
- **Chrome UX Report (CrUX)**: Real-user Core Web Vitals (`LCP`, `INP`, `CLS`, `FCP`, `TTFB`) via CrUX API (requires API key).
- **RIPE Atlas**: Distributed probe latency/DNS observations via public RIPE Atlas API.
- **HTTP Archive**: Technology/page-weight context (clearly marked as non-live research data).
- **Tranco Top Sites**: Optional domain catalog synchronization (`tranco-list.eu`).
