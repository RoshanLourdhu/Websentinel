# WebSentinel

A lightweight, zero-dependency website availability, latency, and TLS certificate monitor with a live local web console and SQLite telemetry storage.

## Features

- **Zero External Dependencies** — Built entirely on the Python 3.10+ standard library (`http.server`, `sqlite3`, `urllib.request`, `ssl`, `concurrent.futures`).
- **Concurrent Probing** — Checks configured HTTPS targets in parallel (`ThreadPoolExecutor`) every 5 minutes, or on demand from the dashboard.
- **TLS Certificate Monitoring** — Independently inspects each target's port 443 certificate expiration (`notAfter`) and flags certificates expiring within 30 days.
- **Live Web Console** — Serves a responsive dashboard at `http://127.0.0.1:8767` featuring:
  - Live target status grid with hostname filtering
  - Hourly latency & failure breakdown (UTC)
  - Incident-start log (first failed check after a success or initial state)
  - Reliability leaderboard scored by observed uptime (80%) and response latency (20%)
- **SQLite Persistence & CSV Export** — Stores all check history automatically in `sentinel.db` and supports one-click raw CSV export (`/report.csv`).

## Requirements

- **Python 3.10+** (standard library only; no third-party packages required)
- Internet access to probe the configured public targets

## Quick Start

1. **Clone the repository:**
   ```bash
   git clone https://github.com/RoshanLourdhu/Websentinel.git
   cd Websentinel
   ```

2. **Start WebSentinel:**
   - **Windows:** Double-click `START_WINDOWS.bat` or run:
     ```bat
     python app.py
     ```
   - **macOS / Linux:**
     ```bash
     python3 app.py
     ```

3. **Open the dashboard:**
   Your default browser will open `http://127.0.0.1:8767` automatically. Keep the terminal running; press `Ctrl+C` to stop.

## Project Structure

```text
WebSentinel/
├── app.py               # HTTP server, probe engine, scheduler, and SQLite persistence
├── index.html           # Single-page live operations dashboard
├── START_WINDOWS.bat    # Windows launcher script
├── tests/
│   └── test_app.py      # Automated unit and HTTP handler tests
├── requirements.txt     # Documents zero third-party runtime dependencies
├── LICENSE              # MIT License
├── .gitignore           # Excludes databases, caches, virtualenvs, and secrets
└── README.md            # Project documentation
```

## HTTP Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the live WebSentinel dashboard (`index.html`) |
| `GET` | `/api` | Returns JSON telemetry (`sites`, `hours`, `incidents`, `running`) |
| `POST` | `/check` | Triggers an immediate background probe sweep |
| `GET` | `/report.csv` | Downloads all recorded checks as a CSV file |

## Configuration & Notes

- **Targets:** Edit the `SITES` list in `app.py` to customize the monitored URLs.
- **Local-only binding:** The server binds strictly to `127.0.0.1:8767`.
- **Observations:** No synthetic history is shipped. `sentinel.db` is created automatically on first run, and failed checks reflect connectivity from the host machine rather than proof of global downtime.
- **Reliability score:** The leaderboard score (`80% * uptime + 20% * latency_score`, where `latency_score` reaches `0` at `2000 ms`) is an illustrative heuristic.

## Running Tests

Run the automated test suite using Python's built-in `unittest` runner:

```bash
python -m unittest discover -s tests -v
```

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
