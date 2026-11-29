"""Proxy HTTP explicite avec tunnel CONNECT et cache Redis optionnel."""

import http.client
import base64
import json
import os
import select
import socket
import socketserver
import sqlite3
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

from redis_cache import (CacheUnavailable, CachedResponse, RedisCache, cache_ttl, can_lookup_cache,
                         is_cacheable, request_requires_revalidation)
from history_db import HistoryDatabase

UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 8000
MAX_BODY_SIZE = int(os.environ.get("WEBSCOPE_MAX_BODY_SIZE", str(10 * 1024 * 1024)))
MAX_INSPECTOR_BODY = 12_000
PROXY_LOG = Path(__file__).parent / "proxy_events.jsonl"
CACHE = RedisCache()
HISTORY = HistoryDatabase()
LOG_LOCK = threading.Lock()
MEMORY_CACHE: dict[str, CachedResponse] = {}
MEMORY_CACHE_LOCK = threading.Lock()


def memory_cache_get(key: str) -> CachedResponse | None:
    with MEMORY_CACHE_LOCK:
        cached = MEMORY_CACHE.get(key)
        if cached and not cached.fresh:
            MEMORY_CACHE.pop(key, None)
            return None
        return cached


def memory_cache_set(key: str, status: int, headers: dict, body: bytes, ttl: int) -> None:
    with MEMORY_CACHE_LOCK:
        MEMORY_CACHE[key] = CachedResponse(status, dict(headers), body, time.time(), ttl)


def filter_hop_by_hop_headers(headers):
    excluded = {"connection", "keep-alive", "proxy-connection", "transfer-encoding",
                "te", "trailer", "upgrade", "proxy-authenticate", "proxy-authorization"}
    for name, value in headers.items():
        if name.lower() == "connection":
            excluded.update(part.strip().lower() for part in value.split(",") if part.strip())
    return {name: value for name, value in headers.items() if name.lower() not in excluded}


class ThreadingProxyServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format_string: str, *args) -> None:
        print(f"[proxy] {format_string % args}")

    def _read_body(self):
        transfer = self.headers.get("Transfer-Encoding", "").lower()
        length_value = self.headers.get("Content-Length")
        if transfer:
            if transfer.strip() != "chunked":
                raise ValueError("Transfer-Encoding non pris en charge")
            chunks, total = [], 0
            while True:
                line = self.rfile.readline(8192)
                if not line or len(line) >= 8192:
                    raise ValueError("Framing chunked invalide")
                try:
                    size = int(line.split(b";", 1)[0].strip(), 16)
                except ValueError as exc:
                    raise ValueError("Taille de chunk invalide") from exc
                if size < 0:
                    raise ValueError("Taille de chunk invalide")
                if size == 0:
                    while self.rfile.readline(8192) not in (b"\r\n", b"\n", b""):
                        pass
                    break
                total += size
                if total > MAX_BODY_SIZE:
                    raise OverflowError("Corps de requête trop volumineux")
                chunk = self.rfile.read(size)
                if len(chunk) != size or self.rfile.read(2) != b"\r\n":
                    raise ValueError("Corps chunked incomplet")
                chunks.append(chunk)
            return b"".join(chunks)
        if length_value is None:
            return b""
        try:
            length = int(length_value)
        except ValueError as exc:
            raise ValueError("Content-Length invalide") from exc
        if length < 0:
            raise ValueError("Content-Length invalide")
        if length > MAX_BODY_SIZE:
            raise OverflowError("Corps de requête trop volumineux")
        body = self.rfile.read(length)
        if len(body) != length:
            raise ValueError("Corps de requête incomplet")
        return body

    def _target(self):
        target = urlsplit(self.path)
        if target.scheme.lower() != "http" or not target.hostname:
            raise ValueError("URL HTTP absolue requise")
        host = target.hostname
        try:
            requested_port = target.port
            port = requested_port or 80
        except ValueError as exc:
            raise ValueError("Port HTTP invalide") from exc
        if host.lower() == "fixit.test":
            if requested_port not in (None, 80, 8010):
                raise ValueError("L'alias fixit.test est réservé au serveur FixIt sur le port 8010")
            host, port = UPSTREAM_HOST, 8010
        elif host.lower() in {"localhost", "127.0.0.1", "::1"} and requested_port is None:
            host, port = UPSTREAM_HOST, UPSTREAM_PORT
        path = target.path or "/"
        if target.query:
            path += "?" + target.query
        return host, port, path, target

    def _forward(self) -> None:
        started = time.perf_counter()
        self.close_connection = True
        request_headers = dict(self.headers.items())
        transaction_id = self.headers.get("X-WebScope-Transaction-ID") or str(uuid.uuid4())
        try:
            host, port, path, target = self._target()
        except ValueError as exc:
            self.send_error(400, str(exc))
            return
        try:
            body = self._read_body()
        except OverflowError as exc:
            self.send_error(413, str(exc))
            return
        except ValueError as exc:
            self.send_error(400, str(exc))
            return

        origin_host = target.hostname
        host_header = f"[{origin_host}]" if ":" in origin_host else origin_host
        if target.port and target.port != 80:
            host_header += f":{target.port}"
        headers = filter_hop_by_hop_headers(self.headers)
        headers.pop("Host", None)
        headers.pop("X-WebScope-Transaction-ID", None)
        headers["Host"] = host_header
        headers["Content-Length"] = str(len(body))
        headers.pop("Expect", None)  # Le client a déjà envoyé le corps après le 100 Continue.

        cache_key = CACHE.key(self.command, f"http://{host_header}{path}", request_headers)
        cache_status, cached = "DISABLED", None
        cache_allowed = can_lookup_cache(self.command, request_headers)
        redis_available = True
        if cache_allowed:
            try:
                cached = CACHE.get(cache_key)
                if cached and cached.fresh and not request_requires_revalidation(request_headers):
                    cache_status = "HIT"
                elif cached:
                    cache_status = "MISS"
                else:
                    cache_status = "MISS"
            except CacheUnavailable as exc:
                redis_available = False
                cached = memory_cache_get(cache_key)
                if cached and cached.fresh and not request_requires_revalidation(request_headers):
                    cache_status = "MEMORY_HIT"
                else:
                    cache_status = "MEMORY_MISS"
                print(f"[proxy] {exc}")
        else:
            cache_status = "BYPASS"

        status, response_body, response_items, error = 502, b"", [], ""
        response_version = None
        if cached and cache_status in {"HIT", "MEMORY_HIT"}:
            status, response_body = cached.status, cached.body
            response_items = list(cached.headers.items())
        else:
            if cache_allowed and cached:
                if request_requires_revalidation(request_headers) or not cached.fresh:
                    if cached.headers.get("ETag"):
                        headers["If-None-Match"] = cached.headers["ETag"]
                    elif cached.headers.get("Last-Modified"):
                        headers["If-Modified-Since"] = cached.headers["Last-Modified"]
                    cache_status = "REVALIDATION"
            connection = http.client.HTTPConnection(host, port, timeout=30)
            try:
                connection.request(self.command, path, body=body or None, headers=headers)
                response = connection.getresponse()
                status, response_body = response.status, response.read()
                response_items = response.getheaders()
                response_version = response.version
                if status == 304 and cached:
                    updated = {name.lower(): (name, value) for name, value in cached.headers.items()}
                    for name, value in response_items:
                        updated[name.lower()] = (name, value)
                    response_items = list(updated.values())
                    status, response_body, cache_status = cached.status, cached.body, "REVALIDATED"
                    merged = dict(response_items)
                    ttl = cache_ttl(merged)
                    if ttl is not None:
                        try:
                            CACHE.set(cache_key, status, merged, response_body, ttl)
                        except CacheUnavailable as exc:
                            memory_cache_set(cache_key, status, merged, response_body, ttl)
                            cache_status = "MEMORY_REVALIDATED"
                            print(f"[proxy] {exc}")
                elif cache_allowed and is_cacheable(self.command, status, request_headers, dict(response_items)):
                    ttl = cache_ttl(dict(response_items))
                    if ttl is not None:
                        try:
                            CACHE.set(cache_key, status, dict(response_items), response_body, ttl)
                            cache_status = "MISS"
                        except CacheUnavailable as exc:
                            memory_cache_set(cache_key, status, dict(response_items), response_body, ttl)
                            cache_status = "MEMORY_MISS"
                            print(f"[proxy] {exc}")
            except (OSError, ValueError, http.client.HTTPException) as exc:
                error = f"Erreur amont : {exc}"
                response_body = error.encode("utf-8")
                response_items = [("Content-Type", "text/plain; charset=utf-8")]
            finally:
                connection.close()

        response_header_map = {}
        set_cookies = []
        for name, value in response_items:
            if name.lower() == "set-cookie":
                set_cookies.append(value)
            response_header_map[name] = value
        if set_cookies:
            response_header_map["set_cookie_values"] = set_cookies
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        proxy = f"{self.server.server_address[0]}:{self.server.server_address[1]}"
        response_header_map.update({
            "X-MyHTTP-Cache": cache_status if redis_available or cache_status.startswith("MEMORY_") else "UNAVAILABLE",
            "X-MyHTTP-Origin": "cache" if cache_status in {
                "HIT", "REVALIDATED", "MEMORY_HIT", "MEMORY_REVALIDATED",
            } else "serveur",
            "X-MyHTTP-Proxy": proxy,
            "X-MyHTTP-Duration-Ms": str(duration_ms),
        })
        preview = response_body[:MAX_INSPECTOR_BODY].decode("utf-8", errors="replace")
        event = {
            "transaction_id": transaction_id, "source": "proxy", "method": self.command,
            "url": f"http://{origin_host}{(': ' + str(target.port)) if target.port else ''}{path}".replace(": ", ":"),
            "scheme": "http", "kind": "Requête via proxy", "origin": response_header_map["X-MyHTTP-Origin"],
            "cache_status": cache_status, "cache_key": cache_key, "proxy": proxy,
            "request_http_version": self.request_version, "response_http_version": f"HTTP/1.{response_version - 10}" if response_version in (10, 11) else None,
            "request_headers": request_headers,
            "request_body": body[:MAX_INSPECTOR_BODY].decode("utf-8", errors="replace"),
            "request_body_size": len(body), "request_body_truncated": len(body) > MAX_INSPECTOR_BODY,
            "request_body_base64": base64.b64encode(body).decode("ascii"),
            "status": status, "status_code": status,
            "status_label": HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "",
            "response_headers": response_header_map, "response_body": preview,
            "response_body_size": len(response_body), "response_body_truncated": len(response_body) > MAX_INSPECTOR_BODY,
            "response_body_base64": base64.b64encode(response_body).decode("ascii"),
            "response_content_type": next((v for n, v in response_items if n.lower() == "content-type"), ""),
            "duration_ms": duration_ms, "error": error,
        }
        try:
            with LOG_LOCK, PROXY_LOG.open("a", encoding="utf-8") as log:
                log.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"[proxy] impossible d'écrire le journal: {exc}")
        try:
            HISTORY.record_transaction(event)
        except (OSError, sqlite3.Error) as exc:
            print(f"[proxy] impossible d'enregistrer l'historique: {exc}")

        self.send_response(status)
        upstream_content_length = next(
            (value for name, value in response_items if name.lower() == "content-length"),
            str(len(response_body)),
        )
        client_content_length = (
            upstream_content_length if self.command == "HEAD" else str(len(response_body))
        )
        self.send_header("Content-Length", client_content_length)
        excluded = {"content-length", "server", "date"}
        connection_tokens = set()
        for name, value in response_items:
            if name.lower() == "connection":
                connection_tokens.update(p.strip().lower() for p in value.split(","))
        excluded.update(connection_tokens)
        excluded.update({"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade"})
        for name, value in response_items:
            if name.lower() == "set_cookie_values":
                continue
            if name.lower() not in excluded:
                self.send_header(name, value)
        for name in ("X-MyHTTP-Cache", "X-MyHTTP-Origin", "X-MyHTTP-Proxy", "X-MyHTTP-Duration-Ms"):
            self.send_header(name, response_header_map[name])
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD" and status not in {204, 304}:
            self.wfile.write(response_body)

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_DELETE = _forward
    do_HEAD = _forward
    do_OPTIONS = _forward
    do_PATCH = _forward

    def do_CONNECT(self) -> None:
        self.close_connection = True
        started = time.perf_counter()
        transaction_id = str(uuid.uuid4())
        host, separator, port_text = self.path.rpartition(":")
        if not separator or not port_text.isdigit():
            self.send_error(400, "Cible CONNECT invalide")
            return
        host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
        port = int(port_text)
        upstream = None
        error = ""
        try:
            upstream = socket.create_connection((host, port), timeout=10)
            self.send_response(200, "Connection Established")
            self.end_headers()
            self.connection.settimeout(30)
            upstream.settimeout(30)
            sockets = [self.connection, upstream]
            while True:
                readable, _, exceptional = select.select(sockets, [], sockets, 30)
                if not readable or exceptional:
                    break
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    (upstream if source is self.connection else self.connection).sendall(data)
        except (OSError, ValueError) as exc:
            error = str(exc)
            print(f"[proxy] tunnel CONNECT {host}:{port}: {exc}")
            if not self.wfile.closed:
                try:
                    self.send_error(502, f"Tunnel CONNECT impossible: {exc}")
                except OSError:
                    pass
        finally:
            if upstream:
                upstream.close()
            event = {"transaction_id": transaction_id, "source": "proxy", "method": "CONNECT",
                     "url": f"https://{host}:{port}", "scheme": "https", "kind": "Tunnel HTTPS (contenu chiffré)",
                     "status": 200 if not error else 502, "status_label": "Connection Established" if not error else "Bad Gateway",
                     "request_headers": dict(self.headers.items()), "request_body": "", "request_body_size": 0,
                     "request_body_base64": "",
                     "response_headers": {}, "response_body": "", "response_body_size": 0,
                     "duration_ms": round((time.perf_counter() - started) * 1000, 1), "error": error,
                     "cache_status": "DISABLED", "origin": "serveur"}
            try:
                with LOG_LOCK, PROXY_LOG.open("a", encoding="utf-8") as log:
                    log.write(json.dumps(event, ensure_ascii=False) + "\n")
                HISTORY.record_transaction(event)
            except (OSError, sqlite3.Error) as exc:
                print(f"[proxy] impossible d'enregistrer CONNECT: {exc}")


def run_proxy(host: str = "127.0.0.1", port: int = 8888) -> None:
    try:
        PROXY_LOG.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        print(f"[proxy] impossible de vider le journal: {exc}")
    with ThreadingProxyServer((host, port), ProxyHandler) as server:
        print(f"[proxy] démarré sur http://{host}:{port}")
        server.serve_forever()


if __name__ == "__main__":
    run_proxy()
