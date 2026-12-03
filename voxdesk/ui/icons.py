"""Tiny inline SVG icon set (stroke icons, 16px grid)."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .theme import T

_P = {
    "play": '<path d="M4.5 2.5l9 5.5-9 5.5z" fill="{c}" stroke="none"/>',
    "pause": '<rect x="4" y="3" width="3" height="10" fill="{c}" stroke="none"/><rect x="9" y="3" width="3" height="10" fill="{c}" stroke="none"/>',
    "stop": '<rect x="4" y="4" width="8" height="8" rx="1" fill="{c}" stroke="none"/>',
    "prev": '<path d="M12 3L6 8l6 5zM4 3v10"/>',
    "next": '<path d="M4 3l6 5-6 5zM12 3v10"/>',
    "volume": '<path d="M2.5 6h2.5l3.5-3v10L5 10H2.5z"/><path d="M11 5.5a3.5 3.5 0 010 5M12.8 3.6a6 6 0 010 8.8"/>',
    "folder": '<path d="M1.5 4.5h5l1.5 1.5h6.5v7h-13z"/>',
    "folder-open": '<path d="M1.5 4.5h5l1.5 1.5h5.5v1.5M1.5 4.5v8.5h11l2-5.5H4z"/>',
    "chat": '<path d="M2.5 3.5h11v7.5h-6l-3 2.5v-2.5h-2z"/>',
    "file": '<path d="M3.5 1.5h6l3 3v10h-9z"/><path d="M9.5 1.5v3h3"/>',
    "plus": '<path d="M8 3v10M3 8h10"/>',
    "star": '<path d="M8 1.8l1.9 4 4.3.5-3.2 3 .9 4.3L8 11.4l-3.9 2.2.9-4.3-3.2-3 4.3-.5z"/>',
    "star-on": '<path d="M8 1.8l1.9 4 4.3.5-3.2 3 .9 4.3L8 11.4l-3.9 2.2.9-4.3-3.2-3 4.3-.5z" fill="{c}"/>',
    "regen": '<path d="M13 3v3.5H9.5"/><path d="M12.8 6.3A5 5 0 103 9.5"/>',
    "trash": '<path d="M2.5 4h11M6 4V2.5h4V4M4 4l.8 9.5h6.4L12 4"/>',
    "sliders": '<path d="M2 4.5h7M12 4.5h2M2 11.5h2M7 11.5h7"/><circle cx="10.5" cy="4.5" r="1.5"/><circle cx="5.5" cy="11.5" r="1.5"/>',
    "search": '<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5l3.5 3.5"/>',
    "dots": '<circle cx="3.5" cy="8" r=".9" fill="{c}"/><circle cx="8" cy="8" r=".9" fill="{c}"/><circle cx="12.5" cy="8" r=".9" fill="{c}"/>',
    "attach": '<path d="M13 7.5l-5.3 5.3a3.2 3.2 0 01-4.5-4.5l5.6-5.6a2.1 2.1 0 013 3l-5.5 5.5a1 1 0 01-1.5-1.5L10 4.5"/>',
    "x": '<path d="M4 4l8 8M12 4l-8 8"/>',
    "copy": '<rect x="5" y="5" width="8.5" height="8.5" rx="1"/><path d="M3 10.5V2.5h8"/>',
    "eye": '<path d="M1.5 8s2.5-4.5 6.5-4.5S14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z"/><circle cx="8" cy="8" r="2"/>',
    "gear": '<circle cx="8" cy="8" r="2.2"/><path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M3.4 12.6l1.4-1.4M11.2 4.8l1.4-1.4"/>',
    "edit": '<path d="M10.5 2.5l3 3-8 8H2.5v-3z"/><path d="M9 4l3 3"/>',
    "mic": '<rect x="6" y="1.5" width="4" height="8" rx="2"/><path d="M3.5 7.5a4.5 4.5 0 009 0M8 12v2.5M5.5 14.5h5"/>',
    "wave": '<path d="M2 8h1M4.5 5v6M7 3v10M9.5 5.5v5M12 6.5v3M14 8h0"/>',
}


def icon(name: str, color: str | None = None, size: int = 16) -> QIcon:
    c = color or T["muted"]
    body = _P[name].replace("{c}", c)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" stroke="{c}" '
           f'stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    ic = QIcon()
    for scale in (1, 2):
        pm = QPixmap(size * scale, size * scale)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        r.render(p)
        p.end()
        pm.setDevicePixelRatio(scale)
        ic.addPixmap(pm)
    return ic
