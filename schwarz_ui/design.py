"""Lokale Gestaltung nach Sepias Hell- und Dunkelpalette."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

DARK = dict(
    bg="#1b1d21",
    surface="#24272c",
    alt="#2b2f36",
    line="#383d46",
    text="#e8eaed",
    muted="#adb4bf",
    soft="#303a4d",
    link="#8ebaff",
    accent="#2d7ff9",
    action="#246cd9",
    warn="#f3bf5e",
    danger="#ff92a2",
    warning="#3a2f16",
    good="#64c993",
    canvas="#14161a",
    field="#1f2227",
    subdued="#292d34",
    border="#535e6e",
    active="#3a3047",
    brandink="#c3a3e8",
)
LIGHT = dict(
    bg="#f5f6f8",
    surface="#ffffff",
    alt="#eceef2",
    line="#d9dce1",
    text="#1b1d21",
    muted="#5b6169",
    soft="#e5efff",
    link="#1a5ec2",
    accent="#2d7ff9",
    action="#1d66cf",
    warn="#83590a",
    danger="#ba2340",
    warning="#fdf3d7",
    good="#167344",
    canvas="#e1e5eb",
    field="#fafbfd",
    subdued="#f0f2f6",
    border="#b5bdcc",
    active="#f4eefa",
    brandink="#75449b",
)

PATHS = {
    "copy": "M9 8h11v13H9z M15 8V3H4v13h5",
    "trash": "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7",
    "file": "M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6 M9 17h4",
    "open": "M3 19V5h7l2 3h8v3 M3 19l3-8h16l-3 8z",
    "review": "M11 20H4V3h10l4 4v3 M8 8h3 M8 12h2 M20 16a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M19 19l3 3",
    "export": "M4 15v5h16v-5 M12 16V3 M7 8l5-5 5 5",
    "save": "M4 3h13l4 4v14H3V3z M8 3v6h8V3 M8 21v-8h8v8",
    "help": "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 4.7 2.5Q12 12 12 14 M12 17v.2",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M12 2v2m0 16v2 M2 12h2m16 0h2 M5 5l1 1m12 12 1 1 M19 5l-1 1M6 18l-1 1",
    "moon": "M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z",
    "lock": "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 15v2",
    "back": "M15 5l-7 7 7 7",
    "next": "M9 5l7 7-7 7",
    "arrow": "M3 12h17m-7-7 7 7-7 7",
    "plus": "M5 12h14 M12 5v14",
    "minus": "M5 12h14",
    "fit": "M3 4v16 M21 4v16 M6 12h12 M9 9l-3 3 3 3 M15 9l3 3-3 3",
    "draw": "M3 3h4m4 0h2m4 0h4v4m0 4v2m0 4v4h-4m-4 0h-2m-4 0H3v-4m0-4v-2m0-4V3 M8 10h8v4H8z",
    "eye": "M2 12q10-15 20 0-10 15-20 0z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "pointer": "M5 3l15 10-7 1-4 7z",
    "undo": "M9 5L3 11l6 6M4 11h10q7 0 7 8",
    "tick": "M5 12l5 5 9-10",
    "x": "M6 6l12 12 M18 6L6 18",
    "names": "M4 6h2m4 0h10M4 12h2m4 0h10M4 18h2m4 0h10",
    "demo": "M8 3h12v14M4 7h12v14H4z M8 12h4M8 16h4",
    "ocr": "M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M8 8h8m-4 0v8m-2 0h4",
    "warn": "M12 3 2 21h20L12 3Z M12 10v4m0 3v.2",
    "pages": "M5 6H2v15h13v-3 M7 3h14v14H7z M11 7h6m-6 4h6",
}


def svg(data, size, height=None):
    pix = QPixmap(size * 2, (height or size) * 2)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(data.encode()).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return pix


def icon(key, color, size=18):
    return QIcon(
        svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[key]}" stroke="{color}" fill="none" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/></svg>',
            size,
        )
    )


def logo():
    return svg(
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">
    <path d="M6 3H23L30 10V33H6Z" fill="#f2f4ff"/>
    <path d="M23 3V10H30" fill="#bba0e6"/>
    <path d="M11 11H19M11 25H24" stroke="#1b2a5e" stroke-width="2.4"/>
    <rect x="3" y="15" rx="1" width="30" height="6" fill="#b798e1"/>
    </svg>""",
        34,
    )


def illustration(p):
    return svg(
        f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 122">
    <circle cx="100" cy="61" r="60" fill="{p["active"]}"/>
    <g stroke="{p["brandink"]}" fill="none" stroke-linecap="round" stroke-width="2">
    <path d="M30 50h10m-5-5v10M152 19h8m-4-4v8"/><circle cx="168" cy="78" r="3"/>
    <rect x="59" y="23" width="62" height="80" rx="5" transform="rotate(-12 90 63)" fill="{p["surface"]}"/>
    <path d="M82 14h41l17 17v61q0 6-6 6H82q-6 0-6-6V20q0-6 6-6z" fill="{p["surface"]}"/>
    <path d="M122 15v17h17" fill="{p["active"]}"/>
    <path d="M88 35h23m-23 23h39M88 80h14" stroke="{p["border"]}" stroke-width="3"/>
    </g><rect x="87" y="43" width="38" height="7" rx="1.5" fill="{p["brandink"]}"/>
    <rect x="87" y="65" width="26" height="7" rx="1.5" fill="{p["brandink"]}"/>
    <circle cx="133" cy="86" r="20" fill="{p["action"]}" stroke="{p["surface"]}" stroke-width="3"/>
    <path d="M133 95V77m-7 7 7-7 7 7" fill="none" stroke="white" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
        180,
        110,
    )


def box(vertical=True, name="", margin=0, gap=8):
    w = QFrame() if name else QWidget()
    w.setObjectName(name)
    layout = (QVBoxLayout if vertical else QHBoxLayout)(w)
    layout.setContentsMargins(*(margin if isinstance(margin, tuple) else (margin,) * 4))
    layout.setSpacing(gap)
    return w, layout


def lab(text="", role="", wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    w.setWordWrap(wrap)
    return w


def btn(text, slot=None, pic="", role="", tip=""):
    w = QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    w.setProperty("pic", pic)
    if pic:
        w.setIconSize(QSize(18, 18))
    if tip:
        w.setToolTip(tip)
        w.setAccessibleName(tip)
    if slot:
        w.clicked.connect(lambda _=False: slot())
    w.setAutoDefault(False)
    return w


def color_icons(widget, p):
    for w in widget.findChildren(QPushButton):
        pic = w.property("pic")
        if pic:
            name = w.objectName()
            color = (
                p["muted"]
                if not w.isEnabled()
                else "#ffffff"
                if name in ("primary", "quick") or (name == "nav" and w.isChecked())
                else p["warn"]
                if name == "attention"
                else p["link"]
                if w.isChecked() or name == "link"
                else p["text"]
            )
            w.setIcon(icon(pic, color))


def style(p):
    return (
        """
    QFrame#Workspace,QDialog,QMessageBox {background:%(bg)s;}
    QMenu#hitMenu {background:%(surface)s; border:1px solid %(border)s; padding:5px;}
    QMenu#hitMenu::item {padding:8px 16px 8px 10px; border-radius:4px;}
    QMenu#hitMenu::icon {padding-left:6px;}
    QMenu#hitMenu::item:selected {background:%(soft)s;}
    QMenu#hitMenu::item:disabled {color:%(muted)s; font-size:9pt;}
    QMenu#hitMenu::separator {height:1px; background:%(line)s; margin:4px 8px;}
    QWidget {color:%(text)s; font-family:"Segoe UI";font-size:10pt;}
    QLabel {background:transparent; border:none;}
    QLabel#title {font-size:20pt;font-weight:600;}
    QLabel#section {font-size:13pt;font-weight:600;}
    QLabel#head {font-size:11pt;font-weight:600;}
    QLabel#caption {font-size:9pt;color:%(muted)s;}
    QLabel#group {font-weight:600;font-size:9pt;color:%(muted)s;padding:0 6px;}
    QLabel#muted {color:%(muted)s;}
    QLabel#count {font-weight:600;color:%(link)s;font-size:21pt;}
    QLabel#good {color:%(good)s;font-weight:600;}
    QLabel#alert {color:%(warn)s; background:%(warning)s; border-radius:6px; padding:9px;font-size:9pt;}
    QFrame#side {background:%(surface)s;border-right:1px solid %(line)s;}
    QFrame#brand {background:#1b2a5e;border-radius:6px;}
    QLabel#product {color:#c3a3e8;font-size:13pt;font-weight:700;}
    QLabel#origin {color:#f2f4f8;font-size:8pt;letter-spacing:1.6px;font-weight:600;}
    QFrame#card {background:%(surface)s;border:1px solid %(line)s;border-radius:10px;}
    QFrame#bar {background:%(surface)s;border-bottom:1px solid %(line)s;}
    QFrame#panel {background:%(surface)s;border-left:1px solid %(line)s;}
    QFrame#line {background:%(line)s;max-height:1px; min-height:1px;}
    QFrame#drop {border:1px dashed %(border)s;background:%(field)s;border-radius:8px;}
    QFrame#drop[drag="true"] {border:2px dashed %(accent)s;background:%(soft)s;}
    QFrame#desk {background:%(canvas)s;}
    QPushButton {font-weight:500; text-align:center; min-height:20px; padding:7px 12px;border:1px solid %(line)s;border-radius:6px;background:%(surface)s;}
    QPushButton:hover {background:%(alt)s;border-color:%(border)s;}
    QPushButton:pressed {background:%(soft)s;}
    QPushButton#nav,QPushButton#flat,QPushButton#link,QPushButton#tool {background:transparent;border-color:transparent;}
    QPushButton#nav,QPushButton#flat {padding:9px 12px;text-align:left;}
    QPushButton#tool {padding:5px 6px;}
    QPushButton#quick {background:%(action)s;color:white;border:1px solid %(action)s; padding:5px 8px; font-weight:600;}
    QPushButton#quick:hover {background:%(accent)s;}
    QPushButton#quick:disabled {background:%(alt)s; border-color:%(line)s; color:%(muted)s;}
    QLineEdit#quickInput {padding:4px 8px;}
    QLineEdit#quickInput:focus {border:1px solid %(accent)s;}
    QPushButton#attention {background:%(warning)s;color:%(warn)s; border-color:%(warning)s;}
    QPushButton#attention:hover {border-color:%(warn)s;}
    QPushButton#link {color:%(link)s;padding:5px 6px;}
    QPushButton#nav:hover,QPushButton#flat:hover,QPushButton#link:hover,QPushButton#tool:hover {background:%(alt)s;}
    QPushButton#nav:checked {background:#7a4fa3;color:white;font-weight:600;}
    QPushButton#tool:checked {background:%(soft)s;color:%(link)s;}
    QPushButton#primary {background:%(action)s;color:white; border:1px solid %(action)s;font-weight:600;padding:9px 15px;}
    QPushButton#primary:hover {background:%(accent)s;}
    QPushButton#primary:pressed {background:#1654ad;}
    QPushButton:focus,QPushButton#tool:focus,QPushButton#flat:focus,QPushButton#nav:focus,QPushButton#link:focus {border-color:%(accent)s;}
    QPushButton:disabled,QPushButton#primary:disabled,QPushButton#nav:disabled,QPushButton#flat:disabled,QPushButton#tool:disabled {background:transparent;color:%(muted)s;border-color:transparent;}
    QPushButton#primary:disabled {background:%(alt)s;border-color:%(line)s;}
    QLineEdit,QPlainTextEdit {background:%(field)s;border-radius:6px;border:1px solid %(line)s; padding:8px; selection-background-color:%(action)s;selection-color:white;}
    QLineEdit {padding:5px;}
    QLineEdit:focus,QPlainTextEdit:focus {border:1px solid %(accent)s;}
    QCheckBox {spacing:8px;}
    QListWidget {background:transparent;outline:0;border:0;padding:0;}
    QListWidget::item {border-radius:5px;padding:4px;}
    QListWidget::item:hover {background:%(alt)s;}
    QListWidget::item:selected {background:%(soft)s;color:%(link)s;}
    QScrollArea,QGraphicsView {border:none;background:transparent;}
    QScrollBar:vertical {background:transparent;width:11px;margin:0;}
    QScrollBar:horizontal {background:transparent;height:11px;margin:0;}
    QScrollBar::handle {background:%(border)s; border-radius:4px; min-height:28px; min-width:28px; margin:1px;}
    QScrollBar::handle:hover {background:%(muted)s;}
    QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0;}
    QScrollBar::add-page,QScrollBar::sub-page {background:transparent;}
    QProgressBar {background:%(line)s;border:0;border-radius:3px;max-height:6px;min-height:6px;}
    QProgressBar::chunk {background:%(accent)s;border-radius:3px;}
    QToolTip {color:%(text)s;background:%(surface)s;border:1px solid %(border)s;padding:5px;}
    """
        % p
    )
