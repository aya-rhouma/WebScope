"""Gestionnaire de cache HTTP Redis utilisé par le proxy local."""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any


class CacheUnavailable(RuntimeError):
    """Redis n'est pas disponible ou n'est pas correctement configuré."""


@dataclass
class CachedResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    stored_at: float
    ttl: int

    @property
    def fresh(self) -> bool:
        return time.time() < self.stored_at + self.ttl


def parse_cache_control(value: str | None) -> dict[str, str | bool]:
    directives: dict[str, str | bool] = {}
    for item in (value or "").split(","):
        name, separator, argument = item.strip().partition("=")
        if not name:
            continue
        directives[name.lower()] = argument.strip().strip('"') if separator else True
    return directives


def cache_ttl(headers: dict[str, str], default_ttl: int = 60) -> int | None:
    cache_control = next(
        (value for name, value in headers.items() if name.lower() == "cache-control"),
        None,
    )
    directives = parse_cache_control(cache_control)
    if directives.get("no-store") is True or directives.get("private") is True:
        return None
    raw_ttl = directives.get("s-maxage", directives.get("max-age"))
    if raw_ttl is None:
        return default_ttl if directives.get("public") is True else None
    try:
        ttl = int(str(raw_ttl))
    except ValueError:
        return None
    return max(0, ttl)


def is_cacheable(method: str, status: int, request_headers: dict[str, str],
                 response_headers: dict[str, str]) -> bool:
    if method.upper() not in {"GET", "HEAD"} or status < 200 or status >= 400:
        return False
    request_directives = parse_cache_control(
        next((value for name, value in request_headers.items()
              if name.lower() == "cache-control"), None)
    )
    if request_directives.get("no-store") is True:
        return False
    if any(name.lower() == "authorization" for name in request_headers):
        return False
    if any(name.lower() == "cookie" for name in request_headers):
        return False
    return cache_ttl(response_headers) is not None


class RedisCache:
    def __init__(self, url: str = "redis://127.0.0.1:6379/0", prefix: str = "myhttp:"):
        self.url = url
        self.prefix = prefix
        self._client: Any = None

    def _client_or_raise(self) -> Any:
        if self._client is None:
            try:
                import redis
            except ImportError as exc:
                raise CacheUnavailable("Le paquet redis n'est pas installé") from exc
            try:
                self._client = redis.Redis.from_url(self.url, decode_responses=True)
                self._client.ping()
            except (redis.exceptions.RedisError, OSError, TimeoutError, ValueError) as exc:
                raise CacheUnavailable(f"Redis indisponible ({self.url}): {exc}") from exc
        return self._client

    def key(self, method: str, url: str, request_headers: dict[str, str]) -> str:
        vary = "|".join(
            f"{name.lower()}={value}"
            for name, value in sorted(request_headers.items())
            if name.lower() in {"accept", "accept-encoding", "accept-language"}
        )
        digest = hashlib.sha256(f"{method.upper()}|{url}|{vary}".encode()).hexdigest()
        return f"{self.prefix}{digest}"

    def get(self, key: str) -> CachedResponse | None:
        raw = self._client_or_raise().get(key)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
            return CachedResponse(
                status=int(data["status"]),
                headers=dict(data["headers"]),
                body=base64.b64decode(data["body"]),
                stored_at=float(data["stored_at"]),
                ttl=int(data["ttl"]),
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise CacheUnavailable(f"Entrée Redis invalide pour {key}") from exc

    def set(self, key: str, status: int, headers: dict[str, str], body: bytes,
            ttl: int) -> None:
        payload = json.dumps({
            "status": status,
            "headers": headers,
            "body": base64.b64encode(body).decode("ascii"),
            "stored_at": time.time(),
            "ttl": ttl,
        })
        self._client_or_raise().setex(key, max(1, ttl), payload)

    def delete(self, key: str) -> None:
        self._client_or_raise().delete(key)


def response_headers_for_client(headers: dict[str, str]) -> dict[str, str]:
    return {
        name: value for name, value in headers.items()
        if name.lower() not in {"connection", "transfer-encoding", "content-length"}
    }


def last_modified_timestamp(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None
