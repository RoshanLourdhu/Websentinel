# WebSentinel 2.0 — Database Growth & Storage Capacity Report

## 1. Current Measured Storage Consumption
- **Primary Database (`sentinel.db`):** `319,488` bytes (~`312 KB`)
- **WAL File (`sentinel.db-wal`):** `0` bytes (not present / checkpointed)
- **SHM File (`sentinel.db-shm`):** `0` bytes (not present)
- **Backups:**
  - `sentinel.db.bak.20261210T021710Z`: `12,288` bytes (`12 KB`)
  - `sentinel.db.bak.audit.20261210T052133Z`: `233,472` bytes (`228 KB`)
  - **Total Backups:** `245,760` bytes (`240 KB`)
- **ML Model Storage (`models/`):** `0` bytes (not yet created)
- **External Dataset Storage (`tranco_catalog` inside `sentinel.db`):** Included in `319,488` bytes (`100` rows)
- **Total Application Data + Backups on Disk:** `565,248` bytes (~`552 KB`)

## 2. Growth Projections (Estimated — Not Actual Measurements)
Based on observed 14 targets at 5-minute intervals (`288` checks/day/target = `4,032` checks/day, ~`500 bytes/row` including SQLite B-tree & index overhead = `~2.0 MB/day` for continuous 24/7 monitoring):

| Horizon | Estimated `checks` Rows (14 targets, 24/7) | Projected SQLite Size *(Estimate)* |
| :--- | :---: | :---: |
| **30 days** | ~120,960 | ~60 MB |
| **90 days** | ~362,880 | ~180 MB |
| **180 days** | ~725,760 | ~360 MB |
| **365 days** | ~1,471,680 | ~730 MB |

*(Projections assume continuous 24/7 uptime at 300s intervals; intermittent local laptop runs will be proportionally smaller.)*
