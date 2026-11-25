"""Entry point: `voxdesk` or `python -m voxdesk`."""
from __future__ import annotations

import multiprocessing as mp
import sys


def main() -> int:
    mp.freeze_support()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from .paths import load_settings, save_settings
    from .ui.main_window import MainWindow
    from .ui.theme import apply_theme

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Voxdesk")
    app.setDesktopFileName("voxdesk")
    apply_theme(app)
    settings = load_settings()
    save_settings(settings)
    win = MainWindow(settings)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
