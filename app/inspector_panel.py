"""Inspecteur des échanges HTTP visibles par WebScope."""

import base64
import time
from http import HTTPStatus
from urllib.parse import urlsplit

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDockWidget, QLabel, QListWidget, QListWidgetItem, QSplitter, QTabWidget,
    QTextEdit, QVBoxLayout, QWidget,
)


class InspectorPanel(QDockWidget):
    def __init__(self, parent=None):
        super().__init__("HTTP Inspector", parent)
        self.setObjectName("httpInspector")
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)
        self.summary = QLabel("Aucune requête observée")
        self.summary.setWordWrap(True)
        self.requests = QListWidget()
        self.detail_tabs = QTabWidget()
        self.request_details = QTextEdit()
        self.request_details.setReadOnly(True)
        self.request_details.setPlaceholderText("Sélectionnez un échange pour inspecter la requête.")
        self.response_details = QTextEdit()
        self.response_details.setReadOnly(True)
        self.response_details.setPlaceholderText("Sélectionnez un échange pour inspecter la réponse.")
        self.detail_tabs.addTab(self.request_details, "Requête")
        self.detail_tabs.addTab(self.response_details, "Réponse")
        self.cache_events = QListWidget()
        self.detail_tabs.addTab(self.cache_events, "Cache")
        self.history = QListWidget()
        self.detail_tabs.addTab(self.history, "History")
        self.cookie_events = QListWidget()
        self.cookie_details = QTextEdit()
        self.cookie_details.setReadOnly(True)
        self.cookie_details.setPlaceholderText("Sélectionnez un échange pour voir les détails du cookie.")
        cookies_container = QWidget()
        cookies_layout = QVBoxLayout(cookies_container)
        cookies_layout.setContentsMargins(0, 0, 0, 0)
        cookies_split = QSplitter(Qt.Orientation.Vertical)
        cookies_split.addWidget(self.cookie_events)
        cookies_split.addWidget(self.cookie_details)
        cookies_split.setSizes([140, 210])
        cookies_layout.addWidget(cookies_split)
        self.detail_tabs.addTab(cookies_container, "Cookies")
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.requests)
        split.addWidget(self.detail_tabs)
        split.setSizes([150, 350])
        layout.addWidget(self.summary)
        layout.addWidget(split)
        self.setWidget(container)
        self.requests.currentItemChanged.connect(self._show_details)
        self.cookie_events.currentItemChanged.connect(self._show_cookie_details)

    def add_cache_event(self, event: dict) -> None:
        status = event.get("cache_status", "UNKNOWN")
        url = event.get("url", "")
        item = QListWidgetItem(f"{status}  {event.get('method', '')}  {url}")
        item.setData(Qt.ItemDataRole.UserRole, event)
        self.cache_events.insertItem(0, item)
        while self.cache_events.count() > 500:
            self.cache_events.takeItem(self.cache_events.count() - 1)
        self.summary.setText(
            f"{self.requests.count()} échange(s) · cache: {self.cache_events.count()} événement(s)"
        )

    def add_request(self, request: dict) -> None:
        request = self._with_full_response_body(request)
        if request.get("status") is None and request.get("status_code") is None:
            # The proxy log is polled asynchronously, so its completed entry
            # can reach the UI just before Qt delivers the matching request.
            now = time.monotonic()
            for index in range(self.requests.count()):
                item = self.requests.item(index)
                completed = item.data(Qt.ItemDataRole.UserRole) or {}
                seen_at = completed.get("_inspector_received_at")
                if (
                    completed.get("status") is not None
                    and not completed.get("_interceptor_attached")
                    and seen_at is not None
                    and now - seen_at < 3
                    and completed.get("method") == request.get("method")
                    and self._normalized_url(completed.get("url", ""))
                    == self._normalized_url(request.get("url", ""))
                ):
                    merged = {**request, **completed}
                    merged["transaction_id"] = request.get("transaction_id") or completed.get("transaction_id")
                    merged["kind"] = "Requête HTTP observable · réponse capturée via le proxy"
                    merged["_interceptor_attached"] = True
                    item.setData(Qt.ItemDataRole.UserRole, merged)
                    item.setText(
                        f"{request['method']}  {request['url']}  ·  HTTP · réponse capturée"
                    )
                    self.requests.setCurrentItem(item)
                    self.detail_tabs.setCurrentIndex(1)
                    return

        scheme = request.get("scheme", "http")
        scheme_note = "HTTPS · contenu chiffré" if scheme == "https" else "HTTP"
        item = QListWidgetItem(f"{request['method']}  {request['url']}  ·  {scheme_note}")
        item.setData(Qt.ItemDataRole.UserRole, request)
        self.requests.insertItem(0, item)
        self.requests.setCurrentItem(item)
        if request.get("status") is not None or request.get("status_code") is not None:
            self.detail_tabs.setCurrentIndex(1)
        while self.requests.count() > 500:
            self.requests.takeItem(self.requests.count() - 1)
        self.summary.setText(
            f"{self.requests.count()} échange(s) · cache: {self.cache_events.count()} événement(s)"
        )

    @staticmethod
    def _normalized_url(value: str) -> tuple:
        parsed = urlsplit(value)
        scheme = parsed.scheme.lower()
        port = parsed.port or (443 if scheme == "https" else 80)
        return scheme, (parsed.hostname or "").lower(), port, parsed.path or "/", parsed.query

    @staticmethod
    def _with_full_response_body(event: dict) -> dict:
        encoded_body = event.get("response_body_base64")
        if not encoded_body:
            return event
        try:
            body = base64.b64decode(encoded_body, validate=True)
        except (ValueError, TypeError):
            return event

        content_type = str(event.get("response_content_type", "")).lower()
        is_binary = content_type.startswith(("image/", "audio/", "video/", "application/pdf", "application/octet-stream"))
        if is_binary:
            display_body = "Corps binaire complet (Base64) :\n" + base64.b64encode(body).decode("ascii")
        else:
            try:
                display_body = body.decode("utf-8")
            except UnicodeDecodeError:
                display_body = "Corps non UTF-8 complet (Base64) :\n" + base64.b64encode(body).decode("ascii")
        return {**event, "response_body": display_body}

    def attach_response(self, event: dict) -> bool:
        """Complète une requête WebEngine avec la réponse capturée par le proxy."""
        event = self._with_full_response_body(event)
        method = event.get("method")
        url = event.get("url", "")
        event_url = self._normalized_url(url)
        transaction_id = event.get("transaction_id")
        candidates = []
        for index in range(self.requests.count()):
            item = self.requests.item(index)
            request = item.data(Qt.ItemDataRole.UserRole) or {}
            if (
                request.get("method") == method
                and self._normalized_url(request.get("url", "")) == event_url
                and "status" not in request
                and "status_code" not in request
            ):
                candidates.append((item, request))

        # Prefer the interceptor ID when the proxy received it. Chromium may
        # omit the custom header on some navigations, so fall back to the
        # newest pending request with the same method and normalized URL.
        match = next(
            ((item, request) for item, request in candidates
             if transaction_id and request.get("transaction_id") == transaction_id),
            candidates[0] if candidates else None,
        )
        if match:
            item, request = match
            completed = {**request, **event}
            completed["kind"] = "Requête HTTP observable · réponse capturée via le proxy"
            item.setData(Qt.ItemDataRole.UserRole, completed)
            if self.requests.currentItem() is item:
                self._show_details(item)
                self.detail_tabs.setCurrentIndex(1)
            return True
        return False

    def add_history(self, transaction: dict) -> None:
        status = transaction.get("status", "—")
        cache_status = transaction.get("cache_status") or "—"
        item = QListWidgetItem(
            f"{transaction.get('method', '')}  {transaction.get('url', '')}  · "
            f"{status} · cache {cache_status}"
        )
        item.setData(Qt.ItemDataRole.UserRole, transaction)
        self.history.insertItem(0, item)
        while self.history.count() > 500:
            self.history.takeItem(self.history.count() - 1)

    def add_cookie_event(self, event: dict) -> None:
        url = str(event.get("url", "")).lower()
        if not (
            "127.0.0.1" in url
            or "localhost" in url
            or "[::1]" in url
        ):
            return
        headers = event.get("request_headers", event.get("headers", {})) or {}
        response_headers = event.get("response_headers", {}) or {}
        request_cookie = next(
            (value for name, value in headers.items() if name.lower() == "cookie"),
            "",
        )
        set_cookie_values = event.get("set_cookie_values") or response_headers.get("set_cookie_values") or []
        set_cookie = "\n".join(set_cookie_values) if set_cookie_values else next(
            (value for name, value in response_headers.items()
             if name.lower() == "set-cookie"),
            next(
                (value for name, value in response_headers.items()
                 if name.lower() == "x-myhttp-set-cookie"),
                "",
            ),
        )
        cookie_name = next(
            (value for name, value in response_headers.items()
             if name.lower() == "x-myhttp-cookie-name"),
            "",
        )
        if not request_cookie and not set_cookie and not cookie_name:
            return
        status = event.get("status", "—")
        details = []
        if request_cookie:
            details.append(f"Cookie: {request_cookie}")
        if set_cookie:
            details.append(f"Set-Cookie: {set_cookie}")
        item = QListWidgetItem(
            f"{event.get('method', '')}  {event.get('url', '')}  · "
            f"{status}  ·  {' | '.join(details)}"
        )
        item.setData(Qt.ItemDataRole.UserRole, event)
        self.cookie_events.insertItem(0, item)
        while self.cookie_events.count() > 500:
            self.cookie_events.takeItem(self.cookie_events.count() - 1)
        self.summary.setText(
            f"{self.requests.count()} échange(s) · "
            f"cache: {self.cache_events.count()} événement(s) · "
            f"cookies: {self.cookie_events.count()} événement(s)"
        )

    def _show_cookie_details(self, item, _previous=None) -> None:
        if item is None:
            return
        event = item.data(Qt.ItemDataRole.UserRole)
        headers = event.get("headers", {}) or {}
        response_headers = event.get("response_headers", {}) or {}

        request_cookie = next(
            (value for name, value in headers.items() if name.lower() == "cookie"),
            "",
        )
        set_cookie_values = [
            value for name, value in response_headers.items()
            if name.lower() == "set-cookie"
        ]
        if not set_cookie_values:
            set_cookie_values = [
                value for name, value in response_headers.items()
                if name.lower() == "x-myhttp-set-cookie"
            ]

        cookie_name = next(
            (value for name, value in response_headers.items()
             if name.lower() == "x-myhttp-cookie-name"),
            "",
        )
        cookie_value = next(
            (value for name, value in response_headers.items()
             if name.lower() == "x-myhttp-cookie-value"),
            "",
        )
        lines = [
            f"Échange : {event.get('method', '')} {event.get('url', '')}",
            f"Statut : {event.get('status', 'indisponible')}",
            f"Proxy : {event.get('proxy', 'indisponible')}",
            "",
        ]

        if request_cookie:
            lines.append("Cookie envoyé (requête)")
            for index, cookie in enumerate(request_cookie.split(";"), start=1):
                name, separator, value = cookie.strip().partition("=")
                lines.extend([
                    f"Cookie #{index}",
                    f"  Nom : {name or '(sans nom)'}",
                    f"  Valeur : {value if separator else '(aucune valeur)'}",
                    "  Présence : Cookie (requête)",
                    "",
                ])

        if cookie_name:
            lines.extend([
                "Set-Cookie reçu (réponse)",
                f"  Nom : {cookie_name}",
                f"  Valeur : {cookie_value}",
                f"  Domaine : {next((value for name, value in response_headers.items() if name.lower() == 'x-myhttp-cookie-domain'), '127.0.0.1')}",
                f"  Chemin : {next((value for name, value in response_headers.items() if name.lower() == 'x-myhttp-cookie-path'), '/')}",
                f"  Max-Age : {next((value for name, value in response_headers.items() if name.lower() == 'x-myhttp-cookie-max-age'), 'Session')}",
                f"  Expiration : Session",
                f"  HttpOnly : {'Oui' if next((value for name, value in response_headers.items() if name.lower() == 'x-myhttp-cookie-httponly'), 'false').lower() == 'true' else 'Non'}",
                f"  Secure : {'Oui' if next((value for name, value in response_headers.items() if name.lower() == 'x-myhttp-cookie-secure'), 'false').lower() == 'true' else 'Non'}",
                f"  SameSite : {next((value for name, value in response_headers.items() if name.lower() == 'x-myhttp-cookie-samesite'), '(non spécifié)')}",
                "",
            ])

        set_cookie = "\n".join(set_cookie_values)
        if set_cookie and not cookie_name:
            lines.append("Set-Cookie reçu (réponse)")
            cookie_entries = set_cookie.split("\n")
            for index, raw_cookie in enumerate(cookie_entries, start=1):
                cookie_pair, *attributes = raw_cookie.strip().split(";")
                name, separator, value = cookie_pair.strip().partition("=")
                attributes_lower = [attribute.strip().lower() for attribute in attributes]
                domain = next(
                    (attribute.split("=", 1)[1].strip()
                     for attribute in attributes
                     if attribute.strip().lower().startswith("domain=")),
                    "127.0.0.1",
                )
                path = next(
                    (attribute.split("=", 1)[1].strip()
                     for attribute in attributes
                     if attribute.strip().lower().startswith("path=")),
                    "/",
                )
                max_age = next(
                    (attribute.split("=", 1)[1].strip()
                     for attribute in attributes
                     if attribute.strip().lower().startswith("max-age=")),
                    "Session",
                )
                expires = next(
                    (attribute.split("=", 1)[1].strip()
                     for attribute in attributes
                     if attribute.strip().lower().startswith("expires=")),
                    "Session",
                )
                same_site = next(
                    (attribute.split("=", 1)[1].strip()
                     for attribute in attributes
                     if attribute.strip().lower().startswith("samesite=")),
                    "(non spécifié)",
                )
                lines.extend([
                    f"Cookie #{index}",
                    f"  Nom : {name or '(sans nom)'}",
                    f"  Valeur : {value if separator else '(aucune valeur)'}",
                    f"  Domaine : {domain}",
                    f"  Chemin : {path}",
                    f"  Max-Age : {max_age}",
                    f"  Expiration : {expires}",
                    f"  HttpOnly : {'Oui' if 'httponly' in attributes_lower else 'Non'}",
                    f"  Secure : {'Oui' if 'secure' in attributes_lower else 'Non'}",
                    f"  SameSite : {same_site}",
                    f"  Valeur brute : {raw_cookie}",
                    "",
                ])

        if not request_cookie and not set_cookie:
            lines.append("Aucun cookie accessible dans cet échange.")

        self.cookie_details.setPlainText("\n".join(lines))

    def _show_details(self, item, _previous=None) -> None:
        if item is None:
            return
        request = item.data(Qt.ItemDataRole.UserRole)
        headers = request.get("request_headers", request.get("headers", {}))
        header_text = "\n".join(f"{name}: {value}" for name, value in headers.items()) or "Aucun en-tête accessible"
        request_body = request.get("request_body", request.get("body"))
        if request_body is None:
            body_note = "Non accessible pour cette requête."
        else:
            body_note = request_body or "(vide)"
        request_details = (
            f"Méthode : {request['method']}\nURL : {request['url']}\n"
            f"Version HTTP : {request.get('request_http_version', 'indisponible')}\n"
            f"Type : {request.get('kind', 'Requête HTTP')}\n\n"
            f"En-têtes :\n{header_text}\n\nCorps :\n{body_note}"
        )
        if "request_body_size" in request:
            request_details += f"\n\nTaille du corps : {request['request_body_size']} octet(s)"
        if request.get("proxy"):
            request_details += f"\nPassage par le proxy : {request['proxy']}"
        status = request.get("status_code", request.get("status"))
        if status is None:
            response_details = (
                "Le statut, les en-têtes et le corps de cette réponse ne sont pas fournis par "
                "QWebEngineUrlRequestInterceptor. Ils seront disponibles pour les requêtes manuelles "
                "ou via le proxy."
            )
        else:
            response_headers = request.get("response_headers", {})
            response_header_text = "\n".join(
                f"{name}: {value}" for name, value in response_headers.items()
            ) or "Aucun en-tête reçu"
            response_body = request.get("response_body") or "(vide)"
            status_label = request.get("status_label")
            if not status_label and isinstance(status, int):
                status_label = HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else ""
            status_display = (
                f"{status} {status_label}".strip()
                if status is not None else "indisponible"
            )
            response_details = (
                f"Statut : {status_display}\n"
                f"Version HTTP : {request.get('response_http_version', 'indisponible')}\n"
                f"Durée : {request.get('duration_ms', 'indisponible')} ms\n"
                f"Taille : {request.get('response_body_size', len(request.get('response_body', '').encode('utf-8')))} octet(s)\n"
                f"Origine : {request.get('origin', 'indisponible')}\n\n"
                f"En-têtes :\n{response_header_text}\n\nCorps :\n{response_body}"
            )
            if request.get("error"):
                response_details += f"\n\nErreur réseau : {request['error']}"
        self.request_details.setPlainText(request_details)
        self.response_details.setPlainText(response_details)
