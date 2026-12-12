"""Dual-database connection management (SQLite for local dev, Neon PostgreSQL via psycopg3 pool for cloud)."""

from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Iterator, Optional, Sequence, Union

try:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    _PSYCOPG_AVAILABLE = True
    INTEGRITY_ERRORS: tuple[type[BaseException], ...] = (
        sqlite3.IntegrityError,
        psycopg.errors.IntegrityError,
    )
except ImportError:  # pragma: no cover - fallback when psycopg is not installed
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]
    ConnectionPool = None  # type: ignore[assignment]
    _PSYCOPG_AVAILABLE = False
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)

DbTarget = Union[Path, str]

_POOL_LOCK = threading.Lock()
_PG_POOLS: dict[str, Any] = {}

_TOKEN_RE = re.compile(
    r"('(?:''|[^'])*')"          # single-quoted SQL string literal
    r"|(\?)"                      # positional ? placeholder
    r"|(?<!:):([A-Za-z_][A-Za-z0-9_]*)"  # named :param (not ::cast)
)


def is_postgres_target(db_target: DbTarget) -> bool:
    """Return True if db_target is a PostgreSQL connection URI."""
    return isinstance(db_target, str) and db_target.strip().lower().startswith(
        ("postgresql://", "postgres://")
    )


class DbRow(dict):
    """Dictionary row that also supports integer positional indexing like sqlite3.Row."""

    def __getitem__(self, key: Union[str, int]) -> Any:  # type: ignore[override]
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


def row_values(row: Any) -> tuple[Any, ...]:
    """Return row values as a tuple for both sqlite3.Row and DbRow(dict)."""
    return tuple(row.values()) if isinstance(row, dict) else tuple(row)


def translate_sql_to_postgres(sql: str) -> str:
    """Convert SQLite ? and :name placeholders to psycopg %s and %(name)s outside string literals."""
    def _replace(match: re.Match[str]) -> str:
        if match.group(1) is not None:
            return match.group(1)
        if match.group(2) is not None:
            return "%s"
        return f"%({match.group(3)})s"

    return _TOKEN_RE.sub(_replace, sql)


class PgCursorWrapper:
    """Wraps a psycopg cursor to match sqlite3.Cursor row/attribute ergonomics."""

    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    @property
    def rowcount(self) -> int:
        return int(self._cursor.rowcount)

    def fetchone(self) -> Optional[DbRow]:
        row = self._cursor.fetchone()
        return DbRow(row) if row is not None else None

    def fetchall(self) -> list[DbRow]:
        return [DbRow(r) for r in self._cursor.fetchall()]

    def __iter__(self) -> Iterator[DbRow]:
        for row in self._cursor:
            yield DbRow(row)


class PgConnectionWrapper:
    """Wraps a psycopg connection with sqlite3-compatible execute/executemany/executescript."""

    dialect = "postgres"

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, sql: str, params: Any = None) -> PgCursorWrapper:
        pg_sql = translate_sql_to_postgres(sql)
        cur = self._conn.execute(pg_sql, params) if params is not None else self._conn.execute(pg_sql)
        return PgCursorWrapper(cur)

    def executemany(self, sql: str, seq_of_params: Sequence[Any]) -> None:
        pg_sql = translate_sql_to_postgres(sql)
        with self._conn.cursor() as cur:
            cur.executemany(pg_sql, seq_of_params)

    def executescript(self, sql: str) -> None:
        for stmt in sql.split(";"):
            cleaned = stmt.strip()
            if cleaned:
                self._conn.execute(cleaned)


def _get_pg_pool(dsn: str) -> Any:
    if not _PSYCOPG_AVAILABLE:
        raise RuntimeError(
            "PostgreSQL DATABASE_URL is configured, but psycopg/psycopg_pool are not installed."
        )
    with _POOL_LOCK:
        pool = _PG_POOLS.get(dsn)
        if pool is None:
            pool = ConnectionPool(
                conninfo=dsn,
                min_size=0,
                max_size=5,
                max_idle=240.0,
                timeout=15.0,
                check=ConnectionPool.check_connection,
                open=True,
                kwargs={
                    "row_factory": dict_row,
                    "autocommit": False,
                    "connect_timeout": 10,
                },
            )
            _PG_POOLS[dsn] = pool
        return pool


def close_all_pools() -> None:
    """Close all open PostgreSQL connection pools cleanly on shutdown."""
    with _POOL_LOCK:
        for pool in _PG_POOLS.values():
            try:
                pool.close()
            except Exception:
                pass
        _PG_POOLS.clear()


@contextmanager
def get_connection(db_target: DbTarget) -> Iterator[Any]:
    """Open a transactional SQLite or pooled PostgreSQL connection."""
    if is_postgres_target(db_target):
        pool = _get_pg_pool(str(db_target))
        with pool.connection() as pg_conn:
            try:
                yield PgConnectionWrapper(pg_conn)
                pg_conn.commit()
            except Exception:
                pg_conn.rollback()
                raise
        return

    conn = sqlite3.connect(Path(db_target), timeout=20.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def insert_returning_id(conn: Any, sql: str, params: Any = ()) -> int:
    """Execute an INSERT statement and return the generated primary key ID on both SQLite and PostgreSQL."""
    if getattr(conn, "dialect", "sqlite") == "postgres":
        stripped = sql.rstrip().rstrip(";")
        if "returning " not in stripped.lower():
            stripped = f"{stripped} RETURNING id;"
        row = conn.execute(stripped, params).fetchone()
        if row is None:
            raise RuntimeError("PostgreSQL INSERT ... RETURNING id returned no row")
        return int(row["id"])
    cur = conn.execute(sql, params)
    return int(cur.lastrowid)
