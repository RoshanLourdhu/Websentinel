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

    @classmethod
    def from_env(cls) -> "Settings":
        """Build Settings from WEBSENTINEL_* environment variables."""
        max_workers = min(max(int(os.getenv("WEBSENTINEL_MAX_WORKERS", "6")), 1), 10)
        return cls(
            host=os.getenv("WEBSENTINEL_HOST", "127.0.0.1"),
            port=int(os.getenv("WEBSENTINEL_PORT", "8767")),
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
            open_browser=os.getenv("WEBSENTINEL_OPEN_BROWSER", "true").lower()
            in {"1", "true", "yes"},
        )
