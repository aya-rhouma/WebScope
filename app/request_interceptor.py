"""Capture les métadonnées que Qt WebEngine expose avant l'envoi."""

import uuid

from PySide6.QtCore import QObject, Signal
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor


class RequestInterceptor(QWebEngineUrlRequestInterceptor):
    """Relaye les métadonnées observables vers le thread de l'interface."""

    request_observed = Signal(dict)

    def interceptRequest(self, info):  # noqa: N802 - nom imposé par Qt
        transaction_id = str(uuid.uuid4())
        url = info.requestUrl().toString()
        scheme = info.requestUrl().scheme().lower()
        headers = {
            bytes(name).decode("latin-1", errors="replace"):
            bytes(value).decode("latin-1", errors="replace")
            for name, value in info.httpHeaders().items()
        }
        # Le proxy enlève cet identifiant avant de transmettre la requête amont.
        info.setHttpHeader(b"X-WebScope-Transaction-ID", transaction_id.encode("ascii"))
        headers["X-WebScope-Transaction-ID"] = transaction_id
        self.request_observed.emit({
            "transaction_id": transaction_id,
            "method": bytes(info.requestMethod()).decode("ascii", errors="replace"),
            "url": url,
            "scheme": scheme,
            "headers": headers,
            "kind": "HTTPS chiffré (réponse/corps non observables ici)"
                    if scheme == "https" else "Requête HTTP observable",
        })
