"""Persistance SQLite des échanges HTTP et des événements de cache."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any


DEFAULT_DATABASE_PATH = Path(__file__).parent / "http_history.sqlite3"


class HistoryDatabase:
    """Stocke chaque échange dans une base SQLite locale."""

    def __init__(self, path: str | Path = DEFAULT_DATABASE_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS requests (
                    id INTEGER PRIMARY KEY,
                    transaction_id INTEGER NOT NULL,
                    method TEXT NOT NULL,
                    url TEXT NOT NULL,
                    http_version TEXT,
                    headers_json TEXT NOT NULL,
                    body TEXT NOT NULL,
                    body_size INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (transaction_id) REFERENCES transactions(id)
                );
                CREATE TABLE IF NOT EXISTS responses (
                    id INTEGER PRIMARY KEY,
                    transaction_id INTEGER NOT NULL,
                    status INTEGER,
                    status_label TEXT NOT NULL,
                    http_version TEXT,
                    headers_json TEXT NOT NULL,
                    body TEXT NOT NULL,
                    body_size INTEGER NOT NULL,
                    duration_ms REAL,
                    error TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (transaction_id) REFERENCES transactions(id)
                );
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY,
                    request_id INTEGER,
                    response_id INTEGER,
                    origin TEXT NOT NULL,
                    cache_status TEXT,
                    cache_key TEXT,
                    proxy TEXT,
                    transaction_key TEXT,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (request_id) REFERENCES requests(id),
                    FOREIGN KEY (response_id) REFERENCES responses(id)
                );
                CREATE TABLE IF NOT EXISTS cache_events (
                    id INTEGER PRIMARY KEY,
                    transaction_id INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    method TEXT NOT NULL,
                    url TEXT NOT NULL,
                    cache_key TEXT,
                    details_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (transaction_id) REFERENCES transactions(id)
                );
                CREATE INDEX IF NOT EXISTS idx_transactions_created_at
                    ON transactions(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_cache_events_created_at
                    ON cache_events(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_requests_method ON requests(method);
                CREATE INDEX IF NOT EXISTS idx_requests_url ON requests(url);
                CREATE INDEX IF NOT EXISTS idx_responses_status ON responses(status);
                """
            )
            self._ensure_column(connection, "requests", "body_truncated", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(connection, "requests", "body_base64", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(connection, "responses", "body_truncated", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(connection, "responses", "body_base64", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(connection, "responses", "content_type", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(connection, "transactions", "transaction_key", "TEXT")

    @staticmethod
    def _ensure_column(connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(value or {}, ensure_ascii=False, sort_keys=True)

    def record_transaction(self, event: dict[str, Any]) -> int:
        """Enregistre une transaction et retourne son identifiant."""
        now = time.time()
        request_body = event.get("request_body", event.get("body")) or ""
        response_body = event.get("response_body") or ""
        with closing(self._connect()) as connection, connection:
            transaction = connection.execute(
                """
                INSERT INTO transactions
                    (origin, cache_status, cache_key, proxy, transaction_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.get("origin", "serveur"),
                    event.get("cache_status"),
                    event.get("cache_key"),
                    event.get("proxy"),
                    event.get("transaction_id"),
                    now,
                ),
            )
            transaction_id = transaction.lastrowid
            request = connection.execute(
                """
                INSERT INTO requests
                    (transaction_id, method, url, http_version, headers_json,
                     body, body_size, created_at, body_truncated, body_base64)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    transaction_id,
                    event.get("method", ""),
                    event.get("url", ""),
                    event.get("request_http_version"),
                    self._json(event.get("request_headers", event.get("headers"))),
                    request_body,
                    event.get("request_body_size", len(request_body.encode("utf-8"))),
                    now,
                    int(bool(event.get("request_body_truncated", False))),
                    event.get("request_body_base64", ""),
                ),
            )
            response = connection.execute(
                """
                INSERT INTO responses
                    (transaction_id, status, status_label, http_version,
                     headers_json, body, body_size, duration_ms, error, created_at,
                     body_truncated, body_base64, content_type)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    transaction_id,
                    event.get("status"),
                    event.get("status_label", ""),
                    event.get("response_http_version"),
                    self._json(event.get("response_headers")),
                    response_body,
                    event.get("response_body_size", len(response_body.encode("utf-8"))),
                    event.get("duration_ms"),
                    event.get("error", ""),
                    now,
                    int(bool(event.get("response_body_truncated", False))),
                    event.get("response_body_base64", ""),
                    event.get("response_content_type", ""),
                ),
            )
            connection.execute(
                "UPDATE transactions SET request_id = ?, response_id = ? WHERE id = ?",
                (request.lastrowid, response.lastrowid, transaction_id),
            )
            cache_status = event.get("cache_status")
            if cache_status:
                connection.execute(
                    """
                    INSERT INTO cache_events
                        (transaction_id, event_type, method, url, cache_key,
                         details_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        transaction_id,
                        cache_status,
                        event.get("method", ""),
                        event.get("url", ""),
                        event.get("cache_key"),
                        self._json(event),
                        now,
                    ),
                )
        return int(transaction_id)

    def recent_transactions(self, limit: int = 500) -> list[dict[str, Any]]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT t.id, t.transaction_key AS transaction_id, t.origin, t.cache_status, t.cache_key, t.proxy,
                       t.created_at, r.method, r.url, r.body, r.headers_json,
                       r.http_version AS request_http_version,
                       s.status, s.status_label, s.body AS response_body,
                       s.headers_json AS response_headers_json,
                       r.body_size AS request_body_size, r.body_truncated AS request_body_truncated,
                       r.body_base64 AS request_body_base64,
                       s.body_size AS response_body_size, s.body_truncated AS response_body_truncated,
                       s.body_base64 AS response_body_base64, s.content_type AS response_content_type,
                       s.duration_ms, s.error
                FROM transactions t
                JOIN requests r ON r.id = t.request_id
                JOIN responses s ON s.id = t.response_id
                ORDER BY t.created_at DESC
                LIMIT ?
                """,
                (max(1, min(limit, 5000)),),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["headers"] = self._load_json(item.pop("headers_json"))
            item["response_headers"] = self._load_json(item.pop("response_headers_json"))
            result.append(item)
        return result

    @staticmethod
    def _load_json(value: str | None) -> dict[str, Any]:
        try:
            parsed = json.loads(value) if value else {}
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
