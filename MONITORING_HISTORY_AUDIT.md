# WebSentinel 2.0 — Monitoring History Audit

## 1. `checks` Table Summary
- **Total Records:** `742` (including `36` migrated `legacy-v1` rows)
- **Targets:** `18`
- **Earliest Timestamp:** `2026-12-08T07:13:05.074072+00:00`
- **Latest Timestamp:** `2026-12-10T11:15:29.469462+00:00`
- **Successful / Failed:** `680` successful (`is_up = 1`), `62` failed (`is_up = 0`)
- **Duplicate `(target_id, checked_at)`:** `0`
- **Bad / Missing Timestamps:** `0`
- **Orphaned `target_id`s:** `0` (`PRAGMA foreign_key_check = []`)

## 2. Daily & Hourly Distribution
- **2026-12-08:** `36` checks (`35` up, `1` fail)
- **2026-12-09:** `0` checks
- **2026-12-10:** `706` checks (`645` up, `61` fail)

## 3. Root Cause of Zero Checks on December 9
**Confirmed Cause: Application Downtime (Process Not Running).**  
WebSentinel's `SweepScheduler` runs as an in-process daemon thread inside `app.py` (`uvicorn`). The server was run on December 8 (`07:13Z`), stopped, not run during December 9, and restarted on December 10 (`02:29Z`). There was no database write failure, timezone bug, or reporting query error. To run continuously without manual startup, `app.py` must remain running (or be registered as a Windows Service / Task Scheduler job).
