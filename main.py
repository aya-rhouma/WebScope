"""Point d'entrée de WebScope."""
import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from app.main_window import MainWindow


def main() -> int:
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    sys.argv.append("--proxy-server=http://127.0.0.1:8888")
    app = QApplication(sys.argv)
    app.setApplicationName("WebScope")
    app.setOrganizationName("WebScope")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
