# WebSentinel 2.0 — Updated Implementation Roadmap

> **Purpose:** Reconciles the product requirements in [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md) and [UI_UX_DESIGN.md](UI_UX_DESIGN.md) with [PHASE1_IMPLEMENTATION_PLAN.md](PHASE1_IMPLEMENTATION_PLAN.md).  
> **Classification:** Strictly separates **MVP Features**, **Advanced Features**, and **Future AI Features**.

---

## 1. Dependency Graph

```mermaid
flowchart LR
    P1["Phase 1: Core Refactor & Normalized DB (MVP)"] --> P2["Phase 2: Decomposed Prober, SSRF & Incidents (MVP)"]
    P2 --> P3["Phase 3: Target CRUD, Security Scan & Alerts (MVP)"]
    P3 --> P4["Phase 4: Dashboard 2.0 Core Views (MVP)"]
    P2 --> P5["Phase 5: External Datasets - RIPE & HAR (Advanced)"]
    P4 --> P5
    P5 --> P6["Phase 6: ML Anomaly Detection & Forecasting (Future AI)"]
    P6 --> P7["Phase 7: AI Assistant & Supervised RF (Future AI)"]
```

---

## 2. Feature Classification & Phased Plan

### Tier 1: MVP Features (Phases 1–4)
Essential to transform WebSentinel 1.0 into a safe, multi-target reliability and security monitoring platform.

| Phase | Scope & Deliverables | Dependencies | Priority | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 1: Core Refactor & Normalized DB** | Modular `websentinel/` package, FastAPI + Uvicorn, SQLite WAL, 7-table schema, v1 migration, `/`, `/api`, `/check`, `/report.csv`, `/healthz`. | Existing WebSentinel 1.0 | **P0** | **Completed** |
| **Phase 2: Core Monitoring Intelligence (Stages 1–7)** | Target CRUD (`GET`/`POST`/`PATCH`/`DELETE`), SSRF/DNS-rebinding/redirect protection, decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`), `target_assessments` (`/assess`, `/assessment`), `incidents` lifecycle + MTTR/MTBF, Performance/Network/Security/Reports APIs, and 9-view dark SaaS frontend. | Phase 1 | **P0** | **Completed** |
| **Phase 3: Alerting Dispatchers** | Rule-based `alerts` deduplication, `alert_rules`, `notification_channels`, and Email/Webhook dispatchers. | Phase 2 | **P1** | **Completed** |
| **Phase 4: UI Refinements & Custom Dashboards** | Alert Centre, Notification Settings, Dataset Explorer, AI Insights, and AI Assistant views. | Phase 2 | **P1** | **Completed** |

---

### Tier 2: Advanced Features (Phase 5)
Enriches local telemetry with multi-website comparative analytics and global network benchmarks.

| Phase | Scope & Deliverables | Dependencies | Priority |
| :--- | :--- | :--- | :--- |
| **Phase 5: Performance Analytics & Network Intelligence** | **Performance Analytics** view (P50/P95/P99 percentiles, multi-website comparison, UTC heatmap), **RIPE Atlas** ingestion adapter, **HTTP Archive** baseline adapter, and **Network Intelligence** view (local vs. global RTT divergence diagnosis). | Phase 2, Phase 4 | **P2** |

---

### Tier 3: Future AI Features (Phases 6–7)
Gated on collecting sufficient historical telemetry (7–14+ days for unsupervised models; labeled incident history for supervised models).

| Phase | Scope & Deliverables | Dependencies | Priority |
| :--- | :--- | :--- | :--- |
| **Phase 6: Unsupervised ML & Forecasting** | Feature engineering pipeline (`pandas`), **Isolation Forest** anomaly detection (`scikit-learn`), walk-forward validation, **AI Insights** view, and short-horizon latency forecasting (EWMA / ARIMA / lag regression). | Phase 5 + 7–14 days of checks | **P2** |
| **Phase 7: Supervised Risk & AI Website Assistant** | **Random Forest** failure-risk classifier (activated only once sufficient labeled incident windows exist) and optional **AI Website Assistant** (`POST /api/v2/assistant/query` grounded in read-only SQLite telemetry, with optional Ollama integration). | Phase 6 + labeled incident history | **P3** |

---

## 3. Reconciliation Note with `PHASE1_IMPLEMENTATION_PLAN.md`

- `PHASE1_IMPLEMENTATION_PLAN.md` remains the exact execution blueprint for **Phase 1**.
- The only schema addition discovered during product requirements engineering (`resolved_ip`, `tls_issuer` on `checks`, plus `target_assessments` table) can either be included in Phase 1's initial `migrations.py` DDL (as nullable/empty tables ready for Phase 2/3) or added cleanly via `PRAGMA user_version = 2` in Phase 2 without breaking Phase 1 compatibility.
