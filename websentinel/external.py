"""External dataset integrations: CrUX, HTTP Archive, RIPE Atlas, and Tranco Top Sites."""

from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import zipfile
import httpx

from websentinel.storage import get_connection, get_target_by_id


def _update_source_status(
    db_path: Path,
    source_name: str,
    status: str,
    imported_delta: int = 0,
    error: str | None = None,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE external_source_status SET "
            "last_sync_at = ?, last_status = ?, "
            "imported_count = imported_count + ?, last_error = ? "
            "WHERE source_name = ?;",
            (now, status, imported_delta, error, source_name),
        )


def list_external_sources(db_path: Path) -> list[dict[str, Any]]:
    """Return status metadata for all external dataset sources."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM external_source_status ORDER BY source_name;").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["categories"] = json.loads(d.pop("categories_json", "[]") or "[]")
        d["enabled"] = bool(d["enabled"])
        out.append(d)
    return out


def set_external_source_enabled(db_path: Path, source_name: str, enabled: bool) -> dict[str, Any] | None:
    """Enable or disable an external data source."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE external_source_status SET enabled = ? WHERE source_name = ?;",
            (1 if enabled else 0, source_name),
        )
        if cur.rowcount == 0:
            return None
    return next((s for s in list_external_sources(db_path) if s["source_name"] == source_name), None)


def _is_source_enabled(db_path: Path, source_name: str) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT enabled FROM external_source_status WHERE source_name = ?;",
            (source_name,),
        ).fetchone()
        return bool(row["enabled"]) if row else True


def sync_crux(db_path: Path, target_id: int, form_factor: str = "ALL_FORM_FACTORS") -> dict[str, Any]:
    """Query Chrome UX Report (CrUX) API for real-user Web Vitals (optional)."""
    if not _is_source_enabled(db_path, "crux"):
        return {"source": "crux", "available": False, "ingested": 0, "note": "CrUX integration is disabled."}

    target = get_target_by_id(db_path, target_id)
    if not target:
        raise ValueError("Target not found")

    api_key = os.getenv("WEBSENTINEL_CRUX_API_KEY", "").strip()
    if not api_key:
        msg = "WEBSENTINEL_CRUX_API_KEY is not configured. CrUX lookup requires a Google CrUX API key."
        _update_source_status(db_path, "crux", "requires_configuration", 0, msg)
        return {"source": "crux", "available": False, "ingested": 0, "note": msg}

    parsed = urlparse(target["url"])
    origin = f"{parsed.scheme}://{parsed.netloc}"
    endpoint = f"https://chromeuxreport.googleapis.com/v1/records:queryRecord?key={api_key}"
    req_body: dict[str, Any] = {"origin": origin}
    if form_factor != "ALL_FORM_FACTORS":
        req_body["formFactor"] = form_factor

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(endpoint, json=req_body)
            if resp.status_code == 404:
                msg = f"Origin {origin} is not present in the public CrUX dataset."
                _update_source_status(db_path, "crux", "no_data", 0, msg)
                return {"source": "crux", "available": True, "ingested": 0, "note": msg}
            if resp.status_code == 429:
                msg = "CrUX API rate limit exceeded."
                _update_source_status(db_path, "crux", "rate_limited", 0, msg)
                return {"source": "crux", "available": False, "ingested": 0, "note": msg}
            if resp.status_code != 200:
                msg = f"CrUX API returned HTTP {resp.status_code}"
                _update_source_status(db_path, "crux", "error", 0, msg)
                return {"source": "crux", "available": False, "ingested": 0, "note": msg}

            rec = resp.json().get("record") or {}
            metrics = rec.get("metrics") or {}
            period = rec.get("collectionPeriod") or {}

            def _p75(key: str) -> float | None:
                val = ((metrics.get(key) or {}).get("percentiles") or {}).get("p75")
                return float(val) if val is not None else None

            payload = {
                "origin": origin,
                "form_factor": (rec.get("key") or {}).get("formFactor") or form_factor,
                "lcp_p75_ms": _p75("largest_contentful_paint"),
                "inp_p75_ms": _p75("interaction_to_next_paint"),
                "cls_p75": _p75("cumulative_layout_shift"),
                "fcp_p75_ms": _p75("first_contentful_paint"),
                "rtt_p75_ms": _p75("round_trip_time"),
                "collection_period": period,
            }
            now_iso = datetime.now(timezone.utc).isoformat()
            with get_connection(db_path) as conn:
                conn.execute(
                    "INSERT INTO network_measurements("
                    "target_id, source, vantage_point, rtt_avg_ms, payload_json, measured_at"
                    ") VALUES(?, 'crux', ?, ?, ?, ?);",
                    (target_id, payload["form_factor"], payload["rtt_p75_ms"], json.dumps(payload), now_iso),
                )
            _update_source_status(db_path, "crux", "ok", 1, None)
            return {
                "source": "crux",
                "available": True,
                "ingested": 1,
                "data": payload,
                "note": "CrUX 28-day field Web Vitals imported (not live uptime monitoring).",
            }
    except Exception as exc:
        msg = f"CrUX request failed: {exc}"
        _update_source_status(db_path, "crux", "error", 0, msg)
        return {"source": "crux", "available": False, "ingested": 0, "note": msg}


def sync_ripe_atlas(db_path: Path, target_id: int) -> dict[str, Any]:
    """Fetch public RIPE Atlas ping/HTTP measurements for a target hostname (no paid calls)."""
    if not _is_source_enabled(db_path, "ripe_atlas"):
        return {"source": "ripe_atlas", "available": False, "ingested": 0, "note": "RIPE Atlas is disabled."}

    target = get_target_by_id(db_path, target_id)
    if not target:
        raise ValueError("Target not found")

    hostname = urlparse(target["url"]).hostname or ""
    now_iso = datetime.now(timezone.utc).isoformat()
    api_url = f"https://atlas.ripe.net/api/v2/measurements/?target={hostname}&status=2&page_size=5"

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(api_url, headers={"User-Agent": "WebSentinel/2.0"})
            if resp.status_code == 429:
                msg = "RIPE Atlas rate limit exceeded."
                _update_source_status(db_path, "ripe_atlas", "rate_limited", 0, msg)
                return {"source": "ripe_atlas", "available": False, "ingested": 0, "note": msg}
            if resp.status_code != 200:
                msg = f"RIPE Atlas API returned HTTP {resp.status_code}"
                _update_source_status(db_path, "ripe_atlas", "error", 0, msg)
                return {"source": "ripe_atlas", "available": False, "ingested": 0, "note": msg}

            results = (resp.json().get("results") or [])
            ingested = 0
            with get_connection(db_path) as conn:
                for m in results[:5]:
                    msm_id = m.get("id")
                    if not msm_id:
                        continue
                    res_resp = client.get(
                        f"https://atlas.ripe.net/api/v2/measurements/{msm_id}/latest/?format=json",
                        headers={"User-Agent": "WebSentinel/2.0"},
                    )
                    if res_resp.status_code != 200:
                        continue
                    probes = res_resp.json()
                    if not isinstance(probes, list):
                        continue
                    for p in probes[:5]:
                        rtts = [
                            x.get("rtt")
                            for x in (p.get("result") or [])
                            if isinstance(x, dict) and x.get("rtt") is not None
                        ]
                        rtt_avg = round(sum(rtts) / len(rtts), 2) if rtts else None
                        rtt_min = round(min(rtts), 2) if rtts else None
                        rtt_max = round(max(rtts), 2) if rtts else None
                        conn.execute(
                            "INSERT INTO network_measurements("
                            "target_id, source, vantage_point, country_code, asn, "
                            "rtt_min_ms, rtt_avg_ms, rtt_max_ms, payload_json, measured_at"
                            ") VALUES(?, 'ripe_atlas', ?, ?, ?, ?, ?, ?, ?, ?);",
                            (
                                target_id,
                                f"probe-{p.get('prb_id')}",
                                p.get("country_code"),
                                p.get("asn_v4"),
                                rtt_min,
                                rtt_avg,
                                rtt_max,
                                json.dumps({"measurement_id": msm_id, "type": m.get("type")}),
                                now_iso,
                            ),
                        )
                        ingested += 1
            status_label = "ok" if ingested > 0 else "no_data"
            note = (
                f"Imported {ingested} public RIPE Atlas probe observations."
                if ingested > 0
                else f"No active public RIPE Atlas measurements found for {hostname}."
            )
            _update_source_status(db_path, "ripe_atlas", status_label, ingested, None)
            return {"source": "ripe_atlas", "available": True, "ingested": ingested, "note": note}
    except Exception as exc:
        msg = f"RIPE Atlas unavailable: {exc}"
        _update_source_status(db_path, "ripe_atlas", "error", 0, msg)
        return {"source": "ripe_atlas", "available": False, "ingested": 0, "note": msg}


def sync_http_archive_baseline(db_path: Path, target_id: int) -> dict[str, Any]:
    """Import optional HTTP Archive crawl baseline if WEBSENTINEL_HAR_ENDPOINT is configured."""
    if not _is_source_enabled(db_path, "http_archive"):
        return {"source": "http_archive", "available": False, "ingested": 0, "note": "HTTP Archive is disabled."}

    target = get_target_by_id(db_path, target_id)
    if not target:
        raise ValueError("Target not found")

    endpoint = os.getenv("WEBSENTINEL_HAR_ENDPOINT", "").strip()
    if not endpoint:
        msg = (
            "HTTP Archive BigQuery/export endpoint not configured (WEBSENTINEL_HAR_ENDPOINT). "
            "HTTP Archive provides crawl-based historical page-weight & tech observations, not live uptime."
        )
        _update_source_status(db_path, "http_archive", "requires_configuration", 0, msg)
        return {"source": "http_archive", "available": False, "ingested": 0, "note": msg}

    hostname = urlparse(target["url"]).hostname or ""
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(endpoint, params={"host": hostname})
            if resp.status_code != 200:
                msg = f"HTTP Archive endpoint returned HTTP {resp.status_code}"
                _update_source_status(db_path, "http_archive", "error", 0, msg)
                return {"source": "http_archive", "available": False, "ingested": 0, "note": msg}
            data = resp.json()
            now_iso = datetime.now(timezone.utc).isoformat()
            with get_connection(db_path) as conn:
                conn.execute(
                    "INSERT INTO network_measurements("
                    "target_id, source, vantage_point, baseline_ttfb_ms, payload_json, measured_at"
                    ") VALUES(?, 'http_archive', 'crawl_summary', ?, ?, ?);",
                    (target_id, data.get("p50_ttfb_ms"), json.dumps(data), now_iso),
                )
            _update_source_status(db_path, "http_archive", "ok", 1, None)
            return {
                "source": "http_archive",
                "available": True,
                "ingested": 1,
                "data": data,
                "note": "Crawl-based HTTP Archive observations imported (not live monitoring).",
            }
    except Exception as exc:
        msg = f"HTTP Archive sync failed: {exc}"
        _update_source_status(db_path, "http_archive", "error", 0, msg)
        return {"source": "http_archive", "available": False, "ingested": 0, "note": msg}


def sync_tranco_top_sites(db_path: Path, limit: int = 100) -> dict[str, Any]:
    """Import a manageable sample (top N <= 100) of Tranco domains without auto-monitoring them."""
    if not _is_source_enabled(db_path, "tranco"):
        return {"source": "tranco", "available": False, "ingested": 0, "note": "Tranco is disabled."}

    capped = min(max(int(limit), 1), 100)
    url = "https://tranco-list.eu/top-1m.csv.zip"
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "WebSentinel/2.0"})
            if resp.status_code != 200:
                msg = f"Tranco returned HTTP {resp.status_code}"
                _update_source_status(db_path, "tranco", "error", 0, msg)
                return {"source": "tranco", "available": False, "ingested": 0, "note": msg}

            zf = zipfile.ZipFile(io.BytesIO(resp.content))
            csv_name = zf.namelist()[0]
            rows: list[tuple[int, str, str]] = []
            now_iso = datetime.now(timezone.utc).isoformat()
            with zf.open(csv_name) as f:
                for line in io.TextIOWrapper(f, encoding="utf-8"):
                    parts = line.strip().split(",")
                    if len(parts) == 2 and parts[0].isdigit():
                        rows.append((int(parts[0]), parts[1].strip().lower(), now_iso))
                    if len(rows) >= capped:
                        break

        with get_connection(db_path) as conn:
            conn.execute("DELETE FROM tranco_catalog;")
            conn.executemany(
                "INSERT INTO tranco_catalog(rank, domain, imported_at) VALUES(?, ?, ?) ON CONFLICT DO NOTHING;",
                rows,
            )
        _update_source_status(db_path, "tranco", "ok", len(rows), None)
        return {
            "source": "tranco",
            "available": True,
            "ingested": len(rows),
            "note": f"Imported top {len(rows)} Tranco domains into discovery catalog (not auto-monitored).",
        }
    except Exception as exc:
        msg = f"Tranco sync failed: {exc}"
        _update_source_status(db_path, "tranco", "error", 0, msg)
        return {"source": "tranco", "available": False, "ingested": 0, "note": msg}


def list_tranco_catalog(db_path: Path, search: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Return cached Tranco discovery domains."""
    query = "SELECT rank, domain, imported_at FROM tranco_catalog"
    params: list[object] = []
    if search:
        query += " WHERE LOWER(domain) LIKE ?"
        params.append(f"%{search.strip().lower()}%")
    query += " ORDER BY rank ASC LIMIT ?;"
    params.append(limit)
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def get_external_measurements(db_path: Path, target_id: int) -> dict[str, Any]:
    """Return stored external RIPE Atlas, CrUX, and HTTP Archive records distinctly labeled."""
    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM network_measurements WHERE target_id = ? ORDER BY id DESC LIMIT 100;",
                (target_id,),
            ).fetchall()
        ]
    for r in rows:
        r["payload"] = json.loads(r.pop("payload_json", "{}") or "{}")

    sources = {s["source_name"]: s for s in list_external_sources(db_path)}
    return {
        "target_id": target_id,
        "disclaimer": (
            "External measurements originate from third-party CrUX, HTTP Archive, or RIPE Atlas sources, "
            "not from the local WebSentinel monitoring server."
        ),
        "sources": sources,
        "ripe_atlas": [r for r in rows if r["source"] == "ripe_atlas"],
        "crux": [r for r in rows if r["source"] == "crux"],
        "http_archive": [r for r in rows if r["source"] == "http_archive"],
    }
