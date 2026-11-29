"""Gestionnaire de cache HTTP Redis utilisé par le proxy local."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Mapping


class CacheUnavailable(RuntimeError):
    """Redis n'est pas disponible ou contient une entrée invalide."""


@dataclass
class CachedResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    stored_at: float
    ttl: int

    @property
    def fresh(self) -> bool:
        return (time.time() < self.stored_at + self.ttl
                and parse_cache_control(_header(self.headers, "Cache-Control")).get("no-cache") is not True)


def _split_directives(value: str | None) -> list[str]:
    """Sépare Cache-Control sur les virgules hors de quoted-string."""
    result, current = [], []
    quoted = escaped = False
    for char in value or "":
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\" and quoted:
            current.append(char)
            escaped = True
        elif char == '"':
            quoted = not quoted
            current.append(char)
        elif char == "," and not quoted:
            result.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if current:
        result.append("".join(current).strip())
    return result


def parse_cache_control(value: str | None) -> dict[str, str | bool]:
    directives: dict[str, str | bool] = {}
    for item in _split_directives(value):
        name, separator, argument = item.partition("=")
        if name.strip():
            raw = argument.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] == '"':
                raw = raw[1:-1].replace('\\"', '"').replace('\\\\', '\\')
            directives[name.strip().lower()] = raw if separator else True
    return directives


def _header(headers: Mapping[str, str], name: str, default: str = "") -> str:
    return next((value for key, value in headers.items() if key.lower() == name.lower()), default)


def request_requires_revalidation(headers: Mapping[str, str]) -> bool:
    directives = parse_cache_control(_header(headers, "Cache-Control"))
    return (directives.get("no-cache") is True or directives.get("max-age") == "0"
            or _header(headers, "Pragma").lower().strip() == "no-cache")


def can_lookup_cache(method: str, headers: Mapping[str, str]) -> bool:
    if method.upper() not in {"GET", "HEAD"}:
        return False
    if any(name.lower() in {"authorization", "cookie", "range"} for name in headers):
        return False
    return parse_cache_control(_header(headers, "Cache-Control")).get("no-store") is not True


def cache_ttl(headers: Mapping[str, str], default_ttl: int = 60) -> int | None:
    directives = parse_cache_control(_header(headers, "Cache-Control"))
    if directives.get("no-store") is True or directives.get("private") is True:
        return None
    raw = directives.get("s-maxage", directives.get("max-age"))
    if raw is None:
        return default_ttl if directives.get("public") is True else None
    try:
        return max(0, int(str(raw)))
    except ValueError:
        return None


def is_cacheable(method: str, status: int, request_headers: Mapping[str, str],
                 response_headers: Mapping[str, str]) -> bool:
    if method.upper() not in {"GET", "HEAD"} or status < 200 or status >= 400:
        return False
    if any(name.lower() in {"authorization", "cookie", "range"} for name in request_headers):
        return False
    if parse_cache_control(_header(request_headers, "Cache-Control")).get("no-store") is True:
        return False
    vary = {part.strip().lower() for part in _header(response_headers, "Vary").split(",") if part.strip()}
    supported_vary = {"accept", "accept-encoding", "accept-language"}
    if "*" in vary or not vary.issubset(supported_vary):
        return False
    if any(name.lower() == "set-cookie" for name in response_headers):
        return False
    return cache_ttl(response_headers) is not None


class RedisCache:
    def __init__(self, url: str = "redis://127.0.0.1:6379/0", prefix: str = "myhttp:"):
        self.url, self.prefix, self._client = url, prefix, None

    def _client_or_raise(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import redis
            client = redis.Redis.from_url(self.url, decode_responses=True)
            client.ping()
            self._client = client
            return client
        except (ImportError, Exception) as exc:
            self._client = None
            raise CacheUnavailable(f"Redis indisponible ({self.url}): {exc}") from exc

    def _operation(self, operation, *args):
        try:
            return operation(self._client_or_raise(), *args)
        except CacheUnavailable:
            raise
        except Exception as exc:
            self._client = None
            raise CacheUnavailable(f"Erreur pendant l'opération Redis: {exc}") from exc

    def key(self, method: str, url: str, request_headers: Mapping[str, str]) -> str:
        vary = "|".join(
            f"{name.lower()}={value}" for name, value in sorted(request_headers.items(), key=lambda p: p[0].lower())
            if name.lower() in {"accept", "accept-encoding", "accept-language"}
        )
        digest = hashlib.sha256(f"{method.upper()}|{url}|{vary}".encode()).hexdigest()
        return f"{self.prefix}{digest}"

    def get(self, key: str) -> CachedResponse | None:
        raw = self._operation(lambda client, k: client.get(k), key)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
            return CachedResponse(int(data["status"]), dict(data["headers"]),
                                  base64.b64decode(data["body"], validate=True),
                                  float(data["stored_at"]), int(data["ttl"]))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError, binascii.Error) as exc:
            try:
                self.delete(key)
            except CacheUnavailable:
                pass
            raise CacheUnavailable(f"Entrée Redis invalide pour {key}") from exc

    def set(self, key: str, status: int, headers: Mapping[str, str], body: bytes, ttl: int) -> None:
        payload = json.dumps({"status": status, "headers": dict(headers),
                              "body": base64.b64encode(body).decode("ascii"),
                              "stored_at": time.time(), "ttl": ttl})
        self._operation(lambda client, k, t, p: client.setex(k, max(1, t), p), key, ttl, payload)

    def delete(self, key: str) -> None:
        self._operation(lambda client, k: client.delete(k), key)


def response_headers_for_client(headers: Mapping[str, str]) -> dict[str, str]:
    return {name: value for name, value in headers.items()
            if name.lower() not in {"connection", "keep-alive", "proxy-connection",
                                   "transfer-encoding", "te", "trailer", "upgrade"}}


def last_modified_timestamp(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None
