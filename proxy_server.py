"""Proxy HTTP minimal pour les échanges locaux."""

import socket
import socketserver
import json
import sqlite3
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from redis_cache import (
    CacheUnavailable,
    RedisCache,
    cache_ttl,
    is_cacheable,
)
from history_db import HistoryDatabase


UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 8000
PROXY_LOG = Path(__file__).parent / "proxy_events.jsonl"
CACHE = RedisCache()
HISTORY = HistoryDatabase()


class ThreadingProxyServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format_string: str, *args) -> None:
        print(f"[proxy] {format_string % args}")

    def _forward(self) -> None:
        started = time.perf_counter()
        target = urlsplit(self.path)
        upstream_url = (
            f"http://{UPSTREAM_HOST}:{UPSTREAM_PORT}{target.path}"
            f"{('?' + target.query) if target.query else ''}"
        )
        content_length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(content_length) if content_length else None

        headers = {
            name: value for name, value in self.headers.items()
            if name.lower() not in {"proxy-connection", "connection", "host"}
        }
        headers["Host"] = f"{UPSTREAM_HOST}:{UPSTREAM_PORT}"
        cache_key = CACHE.key(self.command, upstream_url, dict(self.headers.items()))
        cache_status = "DISABLED"
        cached = None
        request_cache_control = self.headers.get("Cache-Control", "").lower()
        bypass_cache = "no-store" in request_cache_control
        if not bypass_cache:
            try:
                cached = CACHE.get(cache_key)
                if cached and cached.fresh and "no-cache" not in request_cache_control:
                    cache_status = "HIT"
                elif cached:
                    cache_status = "MISS"
            except CacheUnavailable as exc:
                cache_status = "UNAVAILABLE"
                print(f"[proxy] {exc}")
        else:
            cache_status = "BYPASS"

        if cached and cache_status == "HIT":
            response_body = cached.body
            status = cached.status
            response_headers = cached.headers
            response_version = None
            error = ""
        else:
            if cached and cached.headers.get("ETag") and "no-store" not in request_cache_control:
                headers["If-None-Match"] = cached.headers["ETag"]
                cache_status = "REVALIDATION"
        request = Request(upstream_url, data=body, headers=headers, method=self.command)

        print(f"[proxy] {self.command} {upstream_url}")
        if not (cached and cache_status == "HIT"):
            error = ""
            response_version = None
            try:
                with urlopen(request, timeout=30) as response:
                    response_body = response.read()
                    status = response.status
                    response_headers = response.headers
                    response_version = getattr(response, "version", None)
            except HTTPError as exc:
                status = exc.code
                response_headers = exc.headers
                response_body = exc.read()
                response_version = getattr(exc, "version", None)
            except URLError as exc:
                status = 502
                response_headers = {}
                response_body = str(exc.reason).encode("utf-8")
                error = f"Erreur amont : {exc.reason}"
            except (OSError, ValueError) as exc:
                status = 502
                response_headers = {}
                response_body = str(exc).encode("utf-8")
                error = f"Erreur proxy : {exc}"

            set_cookie_values = []
            if hasattr(response_headers, "get_all"):
                set_cookie_values = response_headers.get_all("Set-Cookie")
            response_headers = dict(response_headers.items())
            set_cookie_value = next(
                (value for name, value in response_headers.items()
                 if name.lower() == "set-cookie"),
                None,
            )
            if set_cookie_values:
                response_headers["Set-Cookie"] = "\n".join(set_cookie_values)
                response_headers["X-MyHTTP-Set-Cookie"] = "\n".join(set_cookie_values)
            elif set_cookie_value:
                response_headers["X-MyHTTP-Set-Cookie"] = set_cookie_value
            if status == 304 and cached:
                status = cached.status
                response_body = cached.body
                response_headers = {**cached.headers, **response_headers}
                cache_status = "REVALIDATED"
            elif is_cacheable(self.command, status, dict(self.headers.items()), response_headers):
                ttl = cache_ttl(response_headers)
                try:
                    if ttl is not None:
                        CACHE.set(cache_key, status, response_headers, response_body, ttl)
                        cache_status = "MISS"
                except CacheUnavailable as exc:
                    cache_status = "UNAVAILABLE"
                    print(f"[proxy] {exc}")

        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        response_header_map = {
            name: value for name, value in response_headers.items()
        }
        response_header_map["X-MyHTTP-Cache"] = cache_status
        response_header_map["X-MyHTTP-Origin"] = "cache" if cache_status in {"HIT", "REVALIDATED"} else "serveur"
        response_header_map["X-MyHTTP-Proxy"] = f"{self.server.server_address[0]}:{self.server.server_address[1]}"
        response_header_map["X-MyHTTP-Duration-Ms"] = str(duration_ms)
        response_http_version = (
            f"HTTP/{response_version / 10:.1f}"
            if isinstance(response_version, int) else None
        )
        event = {
            "method": self.command,
            "url": upstream_url,
            "scheme": "http",
            "kind": "Requête locale via le proxy",
            "origin": "cache" if cache_status in {"HIT", "REVALIDATED"} else "serveur",
            "cache_status": cache_status,
            "cache_key": cache_key,
            "proxy": f"{self.server.server_address[0]}:{self.server.server_address[1]}",
            "request_http_version": self.request_version,
            "response_http_version": response_http_version,
            "headers": headers,
            "body": body.decode("utf-8", errors="replace") if body else "",
            "request_body_size": len(body) if body else 0,
            "status": status,
            "status_label": HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "",
            "response_headers": response_header_map,
            "response_body": response_body[:12000].decode("utf-8", errors="replace"),
            "response_body_size": len(response_body),
            "duration_ms": duration_ms,
            "error": error,
        }
        response_headers = response_header_map
        try:
            with PROXY_LOG.open("a", encoding="utf-8") as log:
                log.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"[proxy] impossible d'écrire le journal: {exc}")
        try:
            HISTORY.record_transaction(event)
        except (OSError, sqlite3.Error) as exc:
            print(f"[proxy] impossible d'enregistrer l'historique: {exc}")

        self.send_response(status)
        self.send_header("Content-Length", str(len(response_body)))
        for name, value in response_headers.items():
            if name.lower() not in {"connection", "transfer-encoding", "content-length"}:
                self.send_header(name, value)
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(response_body)

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_DELETE = _forward
    do_HEAD = _forward
    do_OPTIONS = _forward
    do_PATCH = _forward

    def do_CONNECT(self) -> None:
        host, port_text = self.path.rsplit(":", 1)
        port = int(port_text)
        try:
            upstream = socket.create_connection((host, port), timeout=10)
            self.send_response(200, "Connection Established")
            self.end_headers()
            sockets = [self.connection, upstream]
            while True:
                import select
                readable, _, _ = select.select(sockets, [], [], 30)
                if not readable:
                    break
                source = readable[0]
                data = source.recv(65536)
                if not data:
                    break
                (upstream if source is self.connection else self.connection).sendall(data)
        except (OSError, ValueError) as exc:
            self.send_error(502, f"Tunnel CONNECT impossible: {exc}")
        finally:
            if "upstream" in locals():
                upstream.close()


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
