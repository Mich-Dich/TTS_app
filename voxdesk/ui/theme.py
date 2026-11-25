"""Dark theme: design tokens -> QPalette + QSS."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

T = {
    "bg": "#0e1014", "base": "#111318", "panel": "#13161c", "panel2": "#1b2029", "input": "#0e1014",
    "line": "#262c37", "line2": "#333b48", "text": "#e4e7ec", "text2": "#c4cad4", "muted": "#8b93a3",
    "faint": "#5f6878", "accent": "#e8a54b", "accent_dim": "#3a2f1d", "accent_bg": "#16130d",
    "on_accent": "#1a1206", "info": "#7fa8e8", "ok": "#6cc08b", "warn": "#e3c35a", "bad": "#e0716a",
}

QSS = """
* {{ outline: 0; }}
QWidget {{ background: {base}; color: {text}; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {base}; }}
QToolTip {{ background: {panel2}; color: {text}; border: 1px solid {line2}; padding: 4px 6px; }}
QSplitter::handle {{ background: {line}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}

#Sidebar, #Inspector {{ background: {panel}; }}
#Sidebar QTreeWidget {{ background: {panel}; border: 0; }}
#TitleBar, #PlayerBar {{ background: #0b0d10; }}
#PlayerBar {{ border-top: 1px solid {line}; }}
#ChatHeader {{ border-bottom: 1px solid {line}; }}
#Composer {{ border-top: 1px solid {line}; }}

QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {muted}; }}
QLabel[role="faint"] {{ color: {faint}; font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace; font-size: 8.5pt; }}
QLabel[role="section"] {{ color: {faint}; font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace; font-size: 8pt; letter-spacing: 1px; }}
QLabel[role="h1"] {{ font-size: 12pt; font-weight: 600; }}
QLabel[role="crumb"] {{ color: {muted}; }}
QLabel[role="mono"] {{ color: {muted}; font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace; font-size: 8.5pt; }}
QLabel[role="ok"] {{ color: {ok}; font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace; font-size: 8.5pt; }}
QLabel[role="warn"] {{ color: {warn}; }}
QLabel[role="bad"] {{ color: {bad}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
  background: {input}; border: 1px solid {line}; border-radius: 6px; padding: 5px 8px;
  selection-background-color: {accent_dim}; selection-color: {text};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {accent}; }}
QPlainTextEdit#ComposerEdit {{ border: 1px solid {line2}; border-radius: 8px; padding: 8px 10px; }}
QComboBox::drop-down {{ border: 0; width: 18px; }}
QComboBox::down-arrow {{ image: url({arrow}); width: 10px; height: 10px; margin-right: 8px; }}
QComboBox QAbstractItemView {{ background: {panel2}; border: 1px solid {line2}; selection-background-color: {accent_dim}; padding: 2px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: 0; }}

QPushButton {{ background: {panel2}; border: 1px solid {line}; border-radius: 6px; padding: 5px 12px; color: {text2}; }}
QPushButton:hover {{ border-color: {line2}; color: {text}; background: #212734; }}
QPushButton:pressed {{ background: {line}; }}
QPushButton:disabled {{ color: {faint}; background: {panel}; }}
QPushButton[role="primary"] {{ background: {accent}; color: {on_accent}; border: 0; font-weight: 600; padding: 6px 16px; }}
QPushButton[role="primary"]:hover {{ background: #f0b563; }}
QPushButton[role="primary"]:disabled {{ background: {accent_dim}; color: #7a6440; }}
QPushButton[role="ghost"] {{ background: transparent; border: 0; color: {muted}; padding: 3px 6px; }}
QPushButton[role="ghost"]:hover {{ color: {text}; }}
QPushButton[role="danger"]:hover {{ color: {bad}; border-color: {bad}; }}
QToolButton {{ background: transparent; border: 0; color: {muted}; padding: 3px; border-radius: 4px; }}
QToolButton:hover {{ color: {text}; background: {panel2}; }}
QToolButton:checked {{ color: {accent}; }}

QTreeWidget, QListWidget, QTableWidget {{ background: {base}; border: 0; }}
QTreeWidget::item, QListWidget::item {{ padding: 4px 4px; border-radius: 5px; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: #1a1e26; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {accent_dim}; color: {text}; }}
QTreeWidget::branch {{ background: transparent; }}
QHeaderView::section {{ background: {panel}; color: {muted}; border: 0; border-bottom: 1px solid {line}; padding: 6px; font-size: 8.5pt; }}
QTableWidget {{ gridline-color: {line}; }}
QTableWidget::item {{ padding: 2px 6px; }}
QTableWidget::item:selected {{ background: {accent_dim}; color: {text}; }}

QScrollArea {{ border: 0; background: {base}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {line2}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {faint}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {line2}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSlider::groove:horizontal {{ height: 4px; background: {line}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {text}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QProgressBar {{ background: #2a2418; border: 0; border-radius: 2px; height: 4px; max-height: 4px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 2px; }}

QCheckBox {{ background: transparent; spacing: 8px; color: {text2}; }}
QTableView::indicator {{ width: 14px; height: 14px; border: 1px solid {line2}; border-radius: 3px; background: {input}; }}
QTableView::indicator:checked {{ background: {accent}; border-color: {accent}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {line2}; border-radius: 3px; background: {input}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; }}

QMenu {{ background: {panel2}; border: 1px solid {line2}; padding: 4px; }}
QMenu::item {{ padding: 5px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {accent_dim}; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 4px 6px; }}
QTabBar::tab {{ background: transparent; color: {muted}; padding: 6px 12px; border: 0; }}
QTabBar::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; }}
QStatusBar {{ background: #0b0d10; color: {muted}; border-top: 1px solid {line}; }}

#TextCard {{ background: {panel}; border: 1px solid {line}; border-radius: 8px; }}
#AudioCard {{ background: {accent_bg}; border: 1px solid {accent_dim}; border-radius: 8px; }}
#JobCard {{ background: {accent_bg}; border: 1px dashed {accent_dim}; border-radius: 8px; }}
#JobCard[state="error"] {{ border-color: {bad}; }}
#Attachment {{ background: {panel2}; border: 1px solid {line2}; border-radius: 6px; }}
#Chip {{ background: transparent; border: 1px solid {line}; border-radius: 10px; padding: 2px 9px; color: {muted};
         font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace; font-size: 8.5pt; }}
#Chip:hover {{ color: {text}; border-color: {line2}; }}
#Empty {{ color: {faint}; font-size: 11pt; }}
"""


def mono_font(size: float = 9) -> QFont:
    f = QFont()
    for fam in ("IBM Plex Mono", "JetBrains Mono", "DejaVu Sans Mono", "Monospace"):
        if fam in QFontDatabase.families():
            f.setFamily(fam)
            break
    f.setStyleHint(QFont.Monospace)
    f.setPointSizeF(size)
    return f


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    c = lambda k: QColor(T[k])  # noqa: E731
    for role, key in [
        (QPalette.Window, "base"), (QPalette.WindowText, "text"), (QPalette.Base, "input"),
        (QPalette.AlternateBase, "panel"), (QPalette.Text, "text"), (QPalette.Button, "panel2"),
        (QPalette.ButtonText, "text2"), (QPalette.Highlight, "accent_dim"),
        (QPalette.HighlightedText, "text"), (QPalette.ToolTipBase, "panel2"),
        (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "faint"), (QPalette.Link, "info"),
        (QPalette.Mid, "line"), (QPalette.Dark, "bg"),
    ]:
        pal.setColor(role, c(key))
    pal.setColor(QPalette.Disabled, QPalette.Text, c("faint"))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, c("faint"))
    app.setPalette(pal)
    for fam in ("IBM Plex Sans", "Inter", "Cantarell", "Noto Sans", "DejaVu Sans"):
        if fam in QFontDatabase.families():
            f = QFont(fam)
            f.setPointSizeF(10)
            app.setFont(f)
            break
    from ..paths import CACHE_DIR
    arrow = CACHE_DIR / "ui" / "arrow-down.svg"
    muted = T["muted"]
    try:
        arrow.parent.mkdir(parents=True, exist_ok=True)
        arrow.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                         f'<path d="M2 3.5l3 3 3-3" fill="none" stroke="{muted}" stroke-width="1.4" '
                         'stroke-linecap="round" stroke-linejoin="round"/></svg>', "utf-8")
    except OSError:
        pass
    app.setStyleSheet(QSS.format(arrow=arrow.as_posix(), **T))
