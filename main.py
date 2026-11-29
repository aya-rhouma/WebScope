"""Point d'entrée de WebScope."""
import os
import sys

# Qt WebEngine runs Chromium in a separate process. Configure its proxy before
# importing Qt so loopback requests (including localhost campus demos) use it.
_webengine_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
for _flag in (
    "--proxy-server=http://127.0.0.1:8888",
    "--proxy-bypass-list=<-loopback>",
):
    if _flag not in _webengine_flags:
        _webengine_flags = f"{_webengine_flags} {_flag}".strip()
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = _webengine_flags

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from app.main_window import MainWindow


def main() -> int:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WebScope.Browser")
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName("WebScope")
    app.setOrganizationName("WebScope")
    logo_path = os.path.join(os.path.dirname(__file__), "app", "icons", "logo.png")
    if os.path.isfile(logo_path):
        app.setWindowIcon(QIcon(logo_path))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
