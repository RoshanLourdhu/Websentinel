"""Configuration management for WebSentinel."""

from dataclasses import dataclass
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

DEFAULT_SITES: tuple[str, ...] = (
    "https://www.python.org",
    "https://www.wikipedia.org",
    "https://www.mozilla.org",
    "https://www.iana.org",
    "https://www.w3.org",
    "https://www.nasa.gov",
    "https://www.bbc.com",
    "https://www.gnu.org",
    "https://www.debian.org",
    "https://www.kernel.org",
    "https://www.cloudflare.com",
    "https://www.openstreetmap.org",
)


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables with safe defaults."""

    host: str = "127.0.0.1"
    port: int = 8767
    db_path: Path = ROOT_DIR / "sentinel.db"
    index_path: Path = ROOT_DIR / "index.html"
    interval_sec: int = 300
    http_timeout_sec: int = 10
    tls_timeout_sec: int = 5
    max_workers: int = 6
    max_response_bytes: int = 1_048_576
    max_redirects: int = 5
    allowed_ports: tuple[int, ...] = (80, 443)
    allow_private_targets: bool = False
    open_browser: bool = True
    read_only_demo: bool = False
    admin_token: str = ""
    database_url: str = ""

    @property
    def db_target(self) -> Path | str:
        """Return PostgreSQL DATABASE_URL when configured, otherwise local SQLite db_path."""
        return self.database_url or self.db_path

    @classmethod
    def from_env(cls) -> "Settings":
        """Build Settings from WEBSENTINEL_* and Cloud Run / Render (PORT, K_SERVICE, RENDER) env vars."""
        max_workers = min(max(int(os.getenv("WEBSENTINEL_MAX_WORKERS", "6")), 1), 10)
        is_cloud = bool(os.getenv("K_SERVICE") or os.getenv("RENDER") or os.getenv("PORT"))
        host = os.getenv("WEBSENTINEL_HOST") or ("0.0.0.0" if is_cloud else "127.0.0.1")
        port = int(os.getenv("WEBSENTINEL_PORT") or os.getenv("PORT") or "8767")
        open_browser_default = "false" if is_cloud else "true"
        database_url = (
            os.getenv("WEBSENTINEL_DATABASE_URL") or os.getenv("DATABASE_URL") or ""
        ).strip()
        return cls(
            host=host,
            port=port,
            db_path=Path(os.getenv("WEBSENTINEL_DB_PATH", str(ROOT_DIR / "sentinel.db"))),
            index_path=Path(os.getenv("WEBSENTINEL_INDEX_PATH", str(ROOT_DIR / "index.html"))),
            interval_sec=max(int(os.getenv("WEBSENTINEL_INTERVAL_SEC", "300")), 60),
            http_timeout_sec=min(max(int(os.getenv("WEBSENTINEL_HTTP_TIMEOUT_SEC", "10")), 1), 30),
            tls_timeout_sec=min(max(int(os.getenv("WEBSENTINEL_TLS_TIMEOUT_SEC", "5")), 1), 15),
            max_workers=max_workers,
            max_response_bytes=int(os.getenv("WEBSENTINEL_MAX_RESPONSE_BYTES", "1048576")),
            max_redirects=int(os.getenv("WEBSENTINEL_MAX_REDIRECTS", "5")),
            allow_private_targets=os.getenv("WEBSENTINEL_ALLOW_PRIVATE_TARGETS", "false").lower()
            in {"1", "true", "yes"},
            open_browser=os.getenv("WEBSENTINEL_OPEN_BROWSER", open_browser_default).lower()
            in {"1", "true", "yes"},
            read_only_demo=os.getenv("WEBSENTINEL_READ_ONLY_DEMO", "false").lower()
            in {"1", "true", "yes"},
            admin_token=os.getenv("WEBSENTINEL_ADMIN_TOKEN", ""),
            database_url=database_url,
        )
