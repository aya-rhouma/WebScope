"""Fenêtre de navigateur principale pour le MVP WebScope."""
from urllib.parse import quote, quote_plus
from http import HTTPStatus
import base64
import re
import html
import json
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QUrl, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkRequest
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QPushButton, QStackedWidget, QTabBar,
    QTextEdit, QToolButton, QVBoxLayout, QWidget,
)
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtSvg import QSvgRenderer

from app.inspector_panel import InspectorPanel
from app.request_interceptor import RequestInterceptor
from history_db import HistoryDatabase


HOME_HTML = """
<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>WebScope</title><style>
*{box-sizing:border-box}body{margin:0;background:PAGE_BG;color:PAGE_TEXT;font:16px system-ui,sans-serif}
main{max-width:760px;margin:14vh auto;padding:36px}.brand{display:flex;align-items:center;gap:18px;margin-bottom:10px}
.brand img{width:76px;height:76px;object-fit:contain;border-radius:16px}.brand h1{font-size:42px;margin:0;color:PAGE_TEXT}
p{color:PAGE_MUTED;line-height:1.6}.mark{color:PAGE_ACCENT}.hint{margin-top:30px;padding:16px 20px;
border:1px solid PAGE_BORDER;border-radius:12px;background:PAGE_CARD;font-size:14px}
</style><main><div class="brand"><img src="LOGO_SRC" alt="Logo WebScope"><h1>WebScope</h1></div>
<p>Un navigateur de bureau pour explorer le Web et comprendre les échanges HTTP.</p>
<div class="hint">Saisissez une adresse Web dans la barre ci-dessus pour commencer.<br>
Exemples locaux : <b>http://127.0.0.1:8000/</b><br>
Page de test réelle : <b><a href="http://127.0.0.1:8000/tests">http://127.0.0.1:8000/tests</a></b></div></main></html>
"""


def home_url(dark: bool = False) -> QUrl:
    palette = {
        "PAGE_BG": "#111827" if dark else "#f4f7fb",
        "PAGE_TEXT": "#e5eaf2" if dark else "#182230",
        "PAGE_MUTED": "#a8b3c4" if dark else "#566579",
        "PAGE_ACCENT": "#5eead4" if dark else "#0c8576",
        "PAGE_BORDER": "#374151" if dark else "#dce3ec",
        "PAGE_CARD": "#1f2937" if dark else "#ffffff",
    }
    page = HOME_HTML
    for token, value in palette.items():
        page = page.replace(token, value)
    logo_path = Path(__file__).parent / "icons" / "logo.png"
    if logo_path.is_file():
        logo_data = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        page = page.replace("LOGO_SRC", f"data:image/png;base64,{logo_data}")
    else:
        page = page.replace("LOGO_SRC", "")
    return QUrl("data:text/html;charset=utf-8," + quote(page))


HOME_URL = home_url()
HOME_URL_DARK = home_url(True)


class BrowserView(QWebEngineView):
    def __init__(self, create_tab, parent=None):
        super().__init__(parent)
        self._create_tab = create_tab

    def createWindow(self, _window_type):
        return self._create_tab()


class AddressBar(QLineEdit):
    def __init__(self, clear_icon: QIcon, parent=None):
        super().__init__(parent)
        self.setClearButtonEnabled(False)
        self.setTextMargins(0, 0, 28, 0)
        self.clear_button = QToolButton(self)
        self.clear_button.setObjectName("addressClearButton")
        self.clear_button.setIcon(clear_icon)
        self.clear_button.setIconSize(QPixmap(16, 16).size())
        self.clear_button.setToolTip("Effacer l'adresse")
        self.clear_button.setAutoRaise(True)
        self.clear_button.setFixedSize(24, 24)
        self.clear_button.clicked.connect(self.clear)
        self.textChanged.connect(lambda text: self.clear_button.setVisible(bool(text)))
        self.clear_button.setVisible(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.clear_button.move(
            self.width() - self.clear_button.width() - 5,
            (self.height() - self.clear_button.height()) // 2,
        )


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WebScope")
        self._logo_path = Path(__file__).parent / "icons" / "logo.png"
        if self._logo_path.is_file():
            self.setWindowIcon(QIcon(str(self._logo_path)))
        self.resize(1280, 820)
        self.setMinimumSize(760, 520)
        self.dark_theme = False
        proxy = QNetworkProxy(QNetworkProxy.ProxyType.HttpProxy, "127.0.0.1", 8888)
        QNetworkProxy.setApplicationProxy(proxy)
        self._project_root = Path(__file__).parent.parent
        self._local_processes = []
        self._start_local_services()
        self.inspector = InspectorPanel(self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.inspector)
        self.inspector.setMinimumWidth(340)
        self.history = HistoryDatabase()
        try:
            for transaction in reversed(self.history.recent_transactions()):
                self.inspector.add_history(transaction)
                self.inspector.add_cookie_event(transaction)
        except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
            self.statusBar().showMessage(f"Historique SQLite indisponible : {exc}", 10000)
        view_menu = self.menuBar().addMenu("Affichage")
        view_menu.addAction(self.inspector.toggleViewAction())
        self.view_menu = view_menu
        self.request_interceptor = RequestInterceptor(self)
        profile = QWebEngineProfile.defaultProfile()
        profile.setUrlRequestInterceptor(self.request_interceptor)
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
        )
        self.request_interceptor.request_observed.connect(self.inspector.add_request)
        self.network_manager = QNetworkAccessManager(self)
        self.network_manager.setProxy(proxy)
        self._proxy_log_path = Path(__file__).parent.parent / "proxy_events.jsonl"
        self._proxy_log_position = 0
        if self._proxy_log_path.exists():
            self._proxy_log_position = self._proxy_log_path.stat().st_size
        self._proxy_event_timer = QTimer(self)
        self._proxy_event_timer.setInterval(500)
        self._proxy_event_timer.timeout.connect(self._load_proxy_events)
        self._proxy_event_timer.start()
        self._display_urls = {}
        self._response_documents = {}
        self.statusBar().showMessage("Les réponses HTTP sont récupérées via le proxy lorsqu'elles sont disponibles.")

        self.root = QWidget()
        self.root_layout = QVBoxLayout(self.root)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.root_layout.setSpacing(0)
        tab_strip = QWidget()
        tab_strip_layout = QHBoxLayout(tab_strip)
        tab_strip_layout.setContentsMargins(8, 5, 8, 3)
        tab_strip_layout.setSpacing(6)
        self.tabs = QTabBar()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        tab_strip_layout.addWidget(self.tabs, 1)
        self.new_tab_button = self._icon_button("plus", "Nouvel onglet (Ctrl+T)")
        self.new_tab_button.clicked.connect(lambda: self.add_tab(select=True))
        tab_strip_layout.addWidget(self.new_tab_button)
        self.root_layout.addWidget(tab_strip)

        self.view_stack = QStackedWidget()
        navigation_row = QWidget()
        navigation_layout = QHBoxLayout(navigation_row)
        navigation_layout.setContentsMargins(12, 7, 12, 7)
        navigation_layout.setSpacing(7)
        self.back_button = self._icon_button("back", "Précédent")
        self.forward_button = self._icon_button("forward", "Suivant")
        self.reload_button = self._icon_button("link", "Actualiser")
        self.back_button.clicked.connect(lambda: self.current_view().back())
        self.forward_button.clicked.connect(lambda: self.current_view().forward())
        self.reload_button.clicked.connect(lambda: self.current_view().reload())
        for button in (self.back_button, self.forward_button, self.reload_button):
            navigation_layout.addWidget(button)
        self.method_selector = QComboBox()
        self.method_selector.addItems(["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
        self.method_selector.setToolTip("Méthode HTTP de la requête")
        self.method_selector.currentTextChanged.connect(self._set_page_http_method)
        navigation_layout.addWidget(self.method_selector)
        self.address_bar = AddressBar(self._svg_icon("close", "#334155"))
        self.address_bar.setPlaceholderText("URL ou recherche Web")
        self.address_bar.returnPressed.connect(self.navigate)
        navigation_layout.addWidget(self.address_bar, 1)
        self.go_button = self._icon_button("send", "Envoyer la requête")
        self.go_button.clicked.connect(self.navigate)
        navigation_layout.addWidget(self.go_button)
        self.theme_button = self._icon_button("moon", "Activer le thème sombre")
        self.theme_button.clicked.connect(self.toggle_theme)
        navigation_layout.addWidget(self.theme_button)
        self.root_layout.addWidget(navigation_row)

        self.request_title = QLabel("Requête HTTP")
        self.request_title.setObjectName("sectionTitle")
        self.root_layout.addWidget(self.request_title)
        request_form = QWidget()
        form_layout = QHBoxLayout(request_form)
        form_layout.setContentsMargins(12, 0, 12, 7)
        form_layout.setSpacing(10)
        headers_group = QGroupBox("En-têtes HTTP")
        headers_layout = QVBoxLayout(headers_group)
        header_entry_row = QHBoxLayout()
        self.header_name_selector = QComboBox()
        self.header_name_selector.setEditable(True)
        self.header_name_selector.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.header_name_selector.addItems([
            "Accept", "Accept-Encoding", "Accept-Language", "Authorization",
            "Cache-Control", "Content-Type", "Cookie", "If-Modified-Since",
            "If-None-Match", "Origin", "Referer", "Transfer-Encoding", "User-Agent",
        ])
        self.header_name_selector.setMinimumWidth(150)
        self.header_value_input = QComboBox()
        self.header_value_input.setEditable(True)
        self.header_value_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.header_value_input.setMinimumWidth(180)
        self.header_name_selector.currentTextChanged.connect(self._suggest_header_values)
        self._suggest_header_values(self.header_name_selector.currentText())
        add_header_button = QPushButton("Ajouter")
        add_header_button.clicked.connect(self.add_header)
        self.header_value_input.lineEdit().setPlaceholderText("Valeur de l’en-tête")
        self.header_value_input.lineEdit().returnPressed.connect(self.add_header)
        header_entry_row.addWidget(self.header_name_selector, 1)
        header_entry_row.addWidget(QLabel(":"))
        header_entry_row.addWidget(self.header_value_input, 2)
        header_entry_row.addWidget(add_header_button)
        headers_layout.addLayout(header_entry_row)
        header_list_row = QHBoxLayout()
        self.header_list = QListWidget()
        self.header_list.setMinimumHeight(66)
        self.header_list.setMaximumHeight(76)
        self.header_list.setToolTip("En-têtes ajoutés à la requête")
        remove_header_button = QPushButton("Retirer")
        remove_header_button.clicked.connect(self.remove_header)
        header_list_row.addWidget(self.header_list, 1)
        header_list_row.addWidget(remove_header_button)
        headers_layout.addLayout(header_list_row)
        body_group = QGroupBox("Corps de la requête")
        body_layout = QVBoxLayout(body_group)
        self.body_input = QTextEdit()
        self.body_input.setPlaceholderText('{"name": "Produit de test"}')
        self.body_input.setFixedHeight(76)
        body_layout.addWidget(self.body_input)
        form_layout.addWidget(headers_group, 1)
        form_layout.addWidget(body_group, 1)
        self.root_layout.addWidget(request_form)

        self.response_title = QLabel("Réponse HTTP")
        self.response_title.setObjectName("sectionTitle")
        self.root_layout.addWidget(self.response_title)
        response_form = QWidget()
        response_layout = QHBoxLayout(response_form)
        response_layout.setContentsMargins(12, 0, 12, 7)
        response_layout.setSpacing(10)
        status_group = QGroupBox("Statut")
        status_layout = QVBoxLayout(status_group)
        self.response_status = QLabel("En attente d’une réponse")
        self.response_status.setWordWrap(True)
        status_layout.addWidget(self.response_status)
        response_headers_group = QGroupBox("En-têtes de réponse")
        response_headers_layout = QVBoxLayout(response_headers_group)
        self.response_headers_output = QTextEdit()
        self.response_headers_output.setReadOnly(True)
        self.response_headers_output.setPlaceholderText("Les en-têtes reçus s’afficheront ici.")
        self.response_headers_output.setFixedHeight(76)
        response_headers_layout.addWidget(self.response_headers_output)
        response_body_group = QGroupBox("Corps de la réponse")
        response_body_layout = QVBoxLayout(response_body_group)
        self.response_body_output = QTextEdit()
        self.response_body_output.setReadOnly(True)
        self.response_body_output.setPlaceholderText("Le corps reçu s’affichera ici.")
        self.response_body_output.setFixedHeight(76)
        response_body_layout.addWidget(self.response_body_output)
        response_layout.addWidget(status_group, 1)
        response_layout.addWidget(response_headers_group, 2)
        response_layout.addWidget(response_body_group, 2)
        self.root_layout.addWidget(response_form)
        self.request_http_action = QAction("Requête HTTP", self)
        self.request_http_action.setCheckable(True)
        self.request_http_action.setChecked(True)
        self.request_http_action.toggled.connect(self.request_title.setVisible)
        self.request_http_action.toggled.connect(request_form.setVisible)
        self.view_menu.addAction(self.request_http_action)

        self.response_http_action = QAction("Réponse HTTP", self)
        self.response_http_action.setCheckable(True)
        self.response_http_action.setChecked(True)
        self.response_http_action.toggled.connect(self.response_title.setVisible)
        self.response_http_action.toggled.connect(response_form.setVisible)
        self.view_menu.addAction(self.response_http_action)
        self.root_layout.addWidget(self.view_stack, 1)
        self.setCentralWidget(self.root)
        self.apply_theme()
        for shortcut, callback in (("Ctrl+T", lambda: self.add_tab(select=True)),
                                  ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex()))):
            action = QAction(self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
            self.addAction(action)
        self.add_tab(select=True)

    def _icon_button(self, icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setIcon(self._svg_icon(icon_name, "#334155"))
        button.setIconSize(QPixmap(22, 22).size())
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        return button

    @staticmethod
    def _svg_icon(icon_name: str, color: str) -> QIcon:
        svg_path = Path(__file__).parent / "icons" / f"{icon_name}.svg"
        svg_data = svg_path.read_text(encoding="utf-8").replace("currentColor", color).encode("utf-8")
        renderer = QSvgRenderer(QByteArray(svg_data))
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return QIcon(pixmap)

    def toggle_theme(self) -> None:
        self.dark_theme = not self.dark_theme
        self.apply_theme()
        for view, document in list(self._response_documents.items()):
            self._render_response_page(view, document)
        for index in range(self.view_stack.count()):
            view = self.view_stack.widget(index)
            if view.url() == HOME_URL or view.url() == HOME_URL_DARK:
                view.setUrl(home_url(self.dark_theme))

    def apply_theme(self) -> None:
        if self.dark_theme:
            colors = {
                "window": "#111827", "surface": "#1f2937", "field": "#111827",
                "text": "#e5eaf2", "muted": "#a8b3c4", "border": "#374151",
                "hover": "#374151", "selected": "#334155", "accent": "#5eead4",
                "icon": "#e5eaf2",
            }
        else:
            colors = {
                "window": "#f4f7fb", "surface": "#ffffff", "field": "#ffffff",
                "text": "#182230", "muted": "#566579", "border": "#d5dde8",
                "hover": "#e9eef5", "selected": "#dce8f4", "accent": "#0c8576",
                "icon": "#334155",
            }
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background-color: {colors['window']}; color: {colors['text']}; }}
            QMenuBar, QMenu {{ background-color: {colors['surface']}; color: {colors['text']}; }}
            QMenu::item:selected {{ background: {colors['selected']}; }}
            QStatusBar {{ background-color: {colors['surface']}; color: {colors['muted']}; }}
            QToolButton {{ color: {colors['text']}; background: {colors['surface']}; border: 1px solid {colors['border']};
                          border-radius: 8px; min-width: 36px; min-height: 34px; }}
            QToolButton:hover, QPushButton:hover {{ background: {colors['hover']}; }}
            QToolButton#tabCloseButton {{ min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px;
                padding: 0; border: none; background: transparent; border-radius: 5px; }}
            QToolButton#tabCloseButton:hover {{ background: {colors['hover']}; }}
            QToolButton#addressClearButton {{ min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px;
                padding: 0; border: none; background: transparent; border-radius: 5px; }}
            QToolButton#addressClearButton:hover {{ background: {colors['hover']}; }}
            QLineEdit, QTextEdit, QListWidget, QComboBox {{ color: {colors['text']}; background: {colors['field']};
                border: 1px solid {colors['border']}; border-radius: 8px; padding: 7px; selection-background-color: {colors['selected']}; }}
            QPushButton {{ color: {colors['text']}; background: {colors['surface']}; border: 1px solid {colors['border']};
                border-radius: 7px; padding: 6px 10px; }}
            QTabBar {{ background: {colors['window']}; }}
            QTabBar::tab {{ color: {colors['muted']}; background: {colors['surface']}; border: 1px solid {colors['border']};
                padding: 8px 10px; margin: 2px 3px 0 0; min-width: 130px; max-width: 220px;
                border-top-left-radius: 8px; border-top-right-radius: 8px; }}
            QTabBar::tab:selected {{ color: {colors['text']}; background: {colors['selected']}; }}
            QDockWidget {{ color: {colors['text']}; background: {colors['surface']}; }}
            QDockWidget::title {{ background: {colors['surface']}; padding: 8px; }}
            QGroupBox {{ color: {colors['muted']}; border: 1px solid {colors['border']}; border-radius: 8px;
                margin-top: 7px; padding: 5px; }}
            QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 8px; padding: 0 6px; }}
            QLabel {{ color: {colors['text']}; }}
            QLabel#sectionTitle {{ color: {colors['text']}; font-weight: 600; padding: 4px 12px 0; }}
        """)
        if hasattr(self, "back_button"):
            for button, name in ((self.back_button, "back"), (self.forward_button, "forward"),
                                 (self.reload_button, "link"), (self.go_button, "send"),
                                 (self.new_tab_button, "plus")):
                button.setIcon(self._svg_icon(name, colors["icon"]))
            for index in range(self.tabs.count()):
                close_button = self.tabs.tabButton(index, QTabBar.ButtonPosition.RightSide)
                if isinstance(close_button, QToolButton):
                    close_button.setIcon(self._svg_icon("close", colors["icon"]))
            self.address_bar.clear_button.setIcon(self._svg_icon("close", colors["icon"]))
            self.theme_button.setIcon(self._svg_icon("sun" if self.dark_theme else "moon", colors["icon"]))
            self.theme_button.setToolTip("Activer le thème clair" if self.dark_theme else "Activer le thème sombre")

    def add_header(self) -> None:
        name = self.header_name_selector.currentText().strip()
        value = self.header_value_input.currentText().strip()
        if not name or ":" in name or "\r" in name or "\n" in name or "\r" in value or "\n" in value:
            self.statusBar().showMessage("Nom ou valeur d'en-tête invalide.", 5000)
            return
        entry = {"name": name, "value": value}
        for index in range(self.header_list.count()):
            item = self.header_list.item(index)
            existing = item.data(Qt.ItemDataRole.UserRole)
            if existing["name"].lower() == name.lower():
                item.setText(f"{name}: {value}")
                item.setData(Qt.ItemDataRole.UserRole, entry)
                self.header_value_input.setCurrentText("")
                return
        item = QListWidgetItem(f"{name}: {value}")
        item.setData(Qt.ItemDataRole.UserRole, entry)
        self.header_list.addItem(item)
        self.header_value_input.setCurrentText("")

    def _suggest_header_values(self, header_name: str) -> None:
        suggestions = {
            "accept": ["application/json", "text/html", "text/plain", "application/xml", "*/*"],
            "accept-encoding": ["gzip, deflate, br", "gzip, deflate", "identity"],
            "accept-language": ["fr-FR,fr;q=0.9", "en-US,en;q=0.9", "fr"],
            "authorization": ["Bearer <token>", "Basic <identifiants>"],
            "cache-control": ["no-cache", "no-store", "max-age=0", "max-age=3600"],
            "content-type": ["application/json", "application/x-www-form-urlencoded", "text/plain", "multipart/form-data"],
            "cookie": ["session=<valeur>", "name=value"],
            "if-modified-since": ["Wed, 21 Oct 2015 07:28:00 GMT"],
            "if-none-match": ['"<etag>"'],
            "origin": ["http://127.0.0.1:8000", "https://example.com"],
            "referer": ["http://127.0.0.1:8000/", "https://example.com/"],
            "transfer-encoding": ["chunked"],
            "user-agent": ["WebScope", "Mozilla/5.0"],
        }
        current_value = self.header_value_input.currentText() if hasattr(self, "header_value_input") else ""
        self.header_value_input.blockSignals(True)
        self.header_value_input.clear()
        self.header_value_input.addItems(suggestions.get(header_name.strip().lower(), []))
        self.header_value_input.setCurrentText(current_value if current_value in suggestions.get(header_name.strip().lower(), []) else "")
        self.header_value_input.blockSignals(False)

    def remove_header(self) -> None:
        row = self.header_list.currentRow()
        if row >= 0:
            self.header_list.takeItem(row)

    def _load_proxy_events(self) -> None:
        if not self._proxy_log_path.exists():
            return
        try:
            size = self._proxy_log_path.stat().st_size
            if size < self._proxy_log_position:
                self._proxy_log_position = 0
            with self._proxy_log_path.open("r", encoding="utf-8") as log:
                log.seek(self._proxy_log_position)
                lines = log.readlines()
                self._proxy_log_position = log.tell()
        except (OSError, UnicodeDecodeError):
            return

        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            event["_inspector_received_at"] = time.monotonic()
            if not self.inspector.attach_response(event):
                self.inspector.add_request(event)
            self.inspector.add_history(event)
            self.inspector.add_cookie_event(event)
            if event.get("cache_status"):
                self.inspector.add_cache_event(event)

    @staticmethod
    def _port_is_open(host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=0.25):
                return True
        except OSError:
            return False

    def _start_local_services(self) -> None:
        startupinfo = None
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        if not self._port_is_open("127.0.0.1", 8000):
            server = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "server_app:app",
                 "--host", "127.0.0.1", "--port", "8000"],
                cwd=self._project_root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                startupinfo=startupinfo,
            )
            self._local_processes.append(server)
            if not self._wait_for_port("127.0.0.1", 8000):
                self.statusBar().showMessage(
                    "FastAPI n'a pas démarré sur 127.0.0.1:8000.",
                    10000,
                )

        if not self._port_is_open("127.0.0.1", 8888):
            proxy = subprocess.Popen(
                [sys.executable, str(self._project_root / "proxy_server.py")],
                cwd=self._project_root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                startupinfo=startupinfo,
            )
            self._local_processes.append(proxy)
            if not self._wait_for_port("127.0.0.1", 8888):
                self.statusBar().showMessage(
                    "Le proxy n'a pas démarré sur 127.0.0.1:8888.",
                    10000,
                )

    def _wait_for_port(self, host: str, port: int, timeout_seconds: float = 8.0) -> bool:
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self._port_is_open(host, port):
                return True
            time.sleep(0.1)
        return False

    def closeEvent(self, event) -> None:
        for process in self._local_processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
        super().closeEvent(event)

    def _reset_http_panels(self) -> None:
        self.method_selector.setCurrentText("GET")
        self.header_name_selector.setCurrentText("Accept")
        self.header_value_input.setCurrentText("")
        self.header_list.clear()
        self.body_input.clear()
        self.response_status.setText("En attente d’une réponse")
        self.response_headers_output.clear()
        self.response_body_output.clear()

    def current_view(self) -> QWebEngineView:
        return self.view_stack.currentWidget()

    def add_tab(self, url: QUrl | None = None, select: bool = True) -> QWebEngineView:
        view = BrowserView(lambda: self.add_tab(select=True), self)
        settings = view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        view.urlChanged.connect(lambda changed, v=view: self._url_changed(v, changed))
        view.titleChanged.connect(lambda title, v=view: self._title_changed(v, title))
        view.loadFinished.connect(lambda _ok, v=view: self._page_load_finished(v))
        index = self.view_stack.addWidget(view)
        self.tabs.addTab("Nouvel onglet")
        close_button = QToolButton(self.tabs)
        close_button.setObjectName("tabCloseButton")
        close_button.setIcon(self._svg_icon("close", "#334155"))
        close_button.setIconSize(QPixmap(16, 16).size())
        close_button.setToolTip("Fermer l'onglet")
        close_button.setAutoRaise(True)
        close_button.setFixedSize(24, 24)
        close_button.clicked.connect(
            lambda _checked=False, button=close_button: self.close_tab(
                next(
                    (tab_index for tab_index in range(self.tabs.count())
                     if self.tabs.tabButton(tab_index, QTabBar.ButtonPosition.RightSide) is button),
                    -1,
                )
            )
        )
        self.tabs.setTabButton(index, QTabBar.ButtonPosition.RightSide, close_button)
        if select:
            self.tabs.setCurrentIndex(index)
            self.view_stack.setCurrentIndex(index)
            self._reset_http_panels()
        view.setUrl(url or home_url(self.dark_theme))
        return view

    def _set_page_http_method(self, method: str) -> None:
        """Expose le choix de méthode aux applications de démonstration."""
        script = f"window.WebScopeHttpMethod = {json.dumps(method)};"
        for index in range(self.view_stack.count()):
            self.view_stack.widget(index).page().runJavaScript(script)

    def _page_load_finished(self, view: QWebEngineView) -> None:
        self._set_page_http_method(self.method_selector.currentText())
        if view is self.current_view():
            self._sync_navigation()

    def close_tab(self, index: int) -> None:
        if index < 0:
            return
        if self.tabs.count() == 1:
            self.current_view().setUrl(home_url(self.dark_theme))
            self._reset_http_panels()
            return
        view = self.view_stack.widget(index)
        self.view_stack.removeWidget(view)
        self.tabs.removeTab(index)
        view.deleteLater()

    def navigate(self) -> None:
        text = self.address_bar.text().strip()
        if not text:
            return
        method = self.method_selector.currentText()
        if (" " in text or (":" not in text and "." not in text)) and method == "GET":
            url = QUrl("https://www.google.com/search?q=" + quote_plus(text))
        else:
            local_address = bool(re.match(r"^(localhost|127(?:\.\d{1,3}){3}|\[::1\])(?::\d+)?(?:/|$)", text, re.I))
            candidate = text if "://" in text else ("http://" if local_address else "https://") + text
            url = QUrl.fromUserInput(candidate)
            if not url.isValid() or url.scheme().lower() not in {"http", "https"} or not url.host():
                self.statusBar().showMessage("Adresse invalide. Saisissez une URL HTTP/HTTPS ou un terme de recherche.", 5000)
                return
        headers = {}
        for index in range(self.header_list.count()):
            entry = self.header_list.item(index).data(Qt.ItemDataRole.UserRole)
            headers[entry["name"]] = entry["value"]

        request = QNetworkRequest(url)
        try:
            for name, value in headers.items():
                request.setRawHeader(QByteArray(name.encode("latin-1")), QByteArray(value.encode("latin-1")))
        except UnicodeEncodeError:
            self.statusBar().showMessage("Les noms et valeurs d'en-têtes doivent être encodables en Latin-1.", 5000)
            return
        body = self.body_input.toPlainText().encode("utf-8")
        view = self.current_view()
        self._display_urls.pop(view, None)
        self._response_documents.pop(view, None)
        reply = self.network_manager.sendCustomRequest(request, QByteArray(method.encode("ascii")), QByteArray(body))
        context = {
            "view": view, "url": url, "method": method,
            "headers": headers, "body": body.decode("utf-8", errors="replace"),
            "started": time.perf_counter(),
        }
        reply.finished.connect(lambda r=reply, c=context: self._request_finished(r, c))
        self.response_status.setText("Requête en cours…")
        self.response_headers_output.clear()
        self.response_body_output.clear()
        self.statusBar().showMessage(f"{method} {url.toString()} …")
        view.setFocus(Qt.FocusReason.OtherFocusReason)

    def _request_finished(self, reply, context: dict) -> None:
        response_body = bytes(reply.readAll())
        status_code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        response_headers = {
            bytes(name).decode("latin-1", errors="replace"):
            bytes(value).decode("latin-1", errors="replace")
            for name, value in reply.rawHeaderPairs()
        }
        set_cookie_values = [
            bytes(value).decode("latin-1", errors="replace")
            for name, value in reply.rawHeaderPairs()
            if bytes(name).decode("latin-1", errors="replace").lower() == "set-cookie"
        ]
        if set_cookie_values:
            response_headers["Set-Cookie"] = "\n".join(set_cookie_values)
        duration_ms = round((time.perf_counter() - context["started"]) * 1000, 1)
        cache_status = next(
            (value for name, value in response_headers.items()
             if name.lower() == "x-myhttp-cache"),
            "DISABLED",
        )
        response_origin = next(
            (value for name, value in response_headers.items()
             if name.lower() == "x-myhttp-origin"),
            "serveur",
        )
        proxy_origin = next(
            (value for name, value in response_headers.items()
             if name.lower() == "x-myhttp-proxy"),
            None,
        )
        request_record = {
            "method": context["method"], "url": context["url"].toString(),
            "scheme": context["url"].scheme(), "kind": "Requête HTTP manuelle",
            "origin": response_origin,
            "headers": context["headers"],
            "body": context["body"], "request_body_size": len(context["body"].encode("utf-8")),
            "status": status_code,
            "status_label": (
                HTTPStatus(status_code).phrase
                if isinstance(status_code, int) and status_code in HTTPStatus._value2member_map_
                else ""
            ),
            "response_headers": response_headers,
            "response_body": response_body.decode("utf-8", errors="replace"),
            "response_body_size": len(response_body),
            "duration_ms": duration_ms,
            # Qt may report a generic reply error even when an HTTP response
            # with a successful status and body was received through a proxy.
            "error": (
                reply.errorString()
                if reply.error() and not (isinstance(status_code, int) and 200 <= status_code < 400)
                else ""
            ),
            "cache_status": cache_status,
            "proxy": proxy_origin,
        }
        try:
            self.history.record_transaction(request_record)
            self.inspector.add_history(request_record)
        except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
            self.statusBar().showMessage(f"Historique SQLite indisponible : {exc}", 10000)
        self.inspector.add_request(request_record)
        self.inspector.add_cache_event(request_record)
        self.inspector.add_cookie_event(request_record)
        status_text = f"HTTP {status_code}" if status_code is not None else "Statut indisponible"
        status_text += f"\n{duration_ms} ms · {len(response_body)} octet(s)"
        if request_record["error"]:
            status_text += f"\n{request_record['error']}"
        self.response_status.setText(status_text)
        self.response_headers_output.setPlainText(
            "\n".join(f"{name}: {value}" for name, value in response_headers.items())
            or "Aucun en-tête reçu"
        )
        content_type_for_display = next(
            (value for name, value in response_headers.items() if name.lower() == "content-type"), ""
        ).lower()
        if content_type_for_display.startswith(("text/", "application/json", "application/xml", "application/javascript")):
            response_preview = response_body.decode("utf-8", errors="replace")
            if len(response_preview) > 12000:
                response_preview = response_preview[:12000] + "\n… (aperçu tronqué)"
            self.response_body_output.setPlainText(response_preview or "(corps vide)")
        elif response_body:
            self.response_body_output.setPlainText(f"Corps binaire masqué · {len(response_body)} octet(s)")
        else:
            self.response_body_output.setPlainText("(corps vide)")

        content_type = next(
            (value for name, value in response_headers.items() if name.lower() == "content-type"),
            "text/plain; charset=utf-8",
        )
        document = {"body": response_body, "content_type": content_type, "url": context["url"]}
        self._response_documents[context["view"]] = document
        self._display_urls[context["view"]] = context["url"].toString()
        self._render_response_page(context["view"], document)
        self.address_bar.setText(context["url"].toString())
        status_message = f"{context['method']} terminé · statut {status_code if status_code is not None else 'indisponible'} · {duration_ms} ms"
        if request_record["error"]:
            status_message += f" · {request_record['error']}"
        self.statusBar().showMessage(status_message, 8000)
        reply.deleteLater()

    def _render_response_page(self, view: QWebEngineView, document: dict) -> None:
        if self.dark_theme:
            background, foreground, muted, border, card = "#111827", "#e5eaf2", "#a8b3c4", "#374151", "#1f2937"
        else:
            background, foreground, muted, border, card = "#f4f7fb", "#182230", "#566579", "#dce3ec", "#ffffff"
        view.page().setBackgroundColor(QColor(background))
        body = document["body"]
        raw_content_type = document["content_type"]
        mime_type = raw_content_type.split(";", 1)[0].strip().lower()
        base_url = document["url"]
        if not body:
            html_body = (
                f"<!doctype html><meta charset='utf-8'><body style='background:{background};color:{foreground};"
                "font:16px system-ui;padding:24px'>Aucun corps dans la réponse.</body>"
            )
            view.setHtml(html_body, base_url)
            return
        if mime_type in {"text/html", "application/xhtml+xml"}:
            html_body = body.decode("utf-8", errors="replace")
            theme_css = (
                f"<style id='myhttp-theme'>html,body{{background-color:{background} !important;"
                f"color:{foreground} !important}}body{{min-height:100vh}}body *{{color:{foreground} !important;"
                "background-color:transparent !important;border-color:inherit !important}"
                f"a{{color:{'#5eead4' if self.dark_theme else '#0c8576'} !important}}"
                f"pre,code{{background-color:{card} !important}}blockquote{{border-color:{border} !important}}"
                "</style>"
            )
            if re.search(r"<head(?:\s[^>]*)?>", html_body, flags=re.I):
                html_body = re.sub(r"(<head(?:\s[^>]*)?>)", r"\1" + theme_css, html_body, count=1, flags=re.I)
            elif re.search(r"<html(?:\s[^>]*)?>", html_body, flags=re.I):
                html_body = re.sub(r"(<html(?:\s[^>]*)?>)", r"\1<head>" + theme_css + "</head>", html_body, count=1, flags=re.I)
            else:
                html_body = theme_css + html_body
            view.setContent(QByteArray(html_body.encode("utf-8")), raw_content_type, base_url)
        elif mime_type.startswith("image/"):
            view.setContent(QByteArray(body), raw_content_type, base_url)
        else:
            body_text = body.decode("utf-8", errors="replace")
            page = (
                "<!doctype html><meta charset='utf-8'><style>"
                f"body{{margin:0;padding:20px;background:{background};color:{foreground};font:14px ui-monospace,monospace}}"
                f"pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:{card};border:1px solid {border};"
                f"border-radius:8px;padding:16px}}.meta{{color:{muted}}}</style>"
                f"<body><div class='meta'>{html.escape(mime_type or 'text/plain')}</div><pre>"
                f"{html.escape(body_text)}</pre></body>"
            )
            view.setHtml(page, base_url)

    def _url_changed(self, view: QWebEngineView, url: QUrl) -> None:
        if url.scheme() not in {"about", "data"} and url.toString() != self._display_urls.get(view):
            self._display_urls.pop(view, None)
            self._response_documents.pop(view, None)
        if view is self.current_view():
            is_home = url == HOME_URL or url == HOME_URL_DARK
            self.address_bar.setText(self._display_urls.get(view, url.toString() if not is_home else ""))
            self._sync_navigation()

    def _title_changed(self, view: QWebEngineView, title: str) -> None:
        index = self.view_stack.indexOf(view)
        if index >= 0:
            self.tabs.setTabText(index, (title or "Nouvel onglet")[:28])

    def _tab_changed(self, index: int) -> None:
        if index >= 0:
            self.view_stack.setCurrentIndex(index)
        self._sync_navigation()

    def _sync_navigation(self, _index=None) -> None:
        view = self.current_view()
        if view is None:
            return
        self.back_button.setEnabled(view.history().canGoBack())
        self.forward_button.setEnabled(view.history().canGoForward())
        current_url = view.url()
        is_home = current_url == HOME_URL or current_url == HOME_URL_DARK
        self.address_bar.setText(self._display_urls.get(view, current_url.toString() if not is_home else ""))
        title_index = self.tabs.currentIndex()
        tab_title = self.tabs.tabText(title_index) if title_index >= 0 else "WebScope"
        self.setWindowTitle((tab_title or "WebScope") + " — WebScope")
