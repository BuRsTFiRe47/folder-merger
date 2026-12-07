"""Breeze QSS from breeze.py plus the few widgets it does not cover
(date edit + calendar popup, table, list) and a matching QPalette."""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

from .breeze import build_qss, pal


def _extra(p: dict) -> str:
    return f"""
    QDateEdit {{
        background: {p['inset']}; border: 1px solid {p['border']}; border-radius: 4px;
        padding: 6px 30px 6px 8px; selection-background-color: {p['accent']}; selection-color: white;
    }}
    QDateEdit:hover {{ border: 1px solid {p['muted']}; }}
    QDateEdit:focus {{ border: 1px solid {p['accent']}; }}
    QDateEdit::drop-down {{ border: none; width: 26px; }}
    QDateEdit::down-arrow {{ image: none; }}

    QCalendarWidget QWidget {{ background: {p['ctrl']}; color: {p['text']}; }}
    QCalendarWidget QAbstractItemView:enabled {{
        background: {p['inset']}; color: {p['text']};
        selection-background-color: {p['accent']}; selection-color: white; outline: none;
    }}
    QCalendarWidget QAbstractItemView:disabled {{ color: {p['disabled']}; }}
    QCalendarWidget QToolButton {{
        background: transparent; color: {p['text']}; border: none; border-radius: 3px; padding: 4px 8px;
    }}
    QCalendarWidget QToolButton:hover {{ background: {p['ctrl_hover']}; }}
    QCalendarWidget QSpinBox {{ background: {p['inset']}; border: 1px solid {p['border']}; border-radius: 3px; }}

    QListWidget {{
        background: {p['inset']}; border: 1px solid {p['border']}; border-radius: 4px; padding: 2px; outline: none;
    }}
    QListWidget::item {{ padding: 4px 6px; border-radius: 3px; }}
    QListWidget::item:selected {{ background: {p['accent']}; color: white; }}

    QTableWidget {{
        background: {p['inset']}; alternate-background-color: {p['bg']};
        border: 1px solid {p['soft']}; border-radius: 4px; gridline-color: {p['soft']}; outline: none;
        selection-background-color: {p['accent']}; selection-color: white;
    }}
    QTableWidget::item {{ padding: 2px 6px; }}
    QHeaderView {{ background: transparent; }}
    QHeaderView::section {{
        background: {p['ctrl']}; color: {p['muted']}; border: none;
        border-bottom: 1px solid {p['soft']}; padding: 6px 8px;
    }}
    QTableCornerButton::section {{ background: {p['ctrl']}; border: none; }}
    """


def full_qss(theme: str) -> str:
    base = build_qss(theme)          # also selects the active palette in breeze
    return base + _extra(pal())


def make_palette() -> QPalette:
    """Native popups (file dialogs, message boxes) follow the theme too."""
    p = pal()
    qp = QPalette()
    roles = {
        QPalette.Window: p["bg"], QPalette.WindowText: p["text"],
        QPalette.Base: p["inset"], QPalette.AlternateBase: p["bg"],
        QPalette.Text: p["text"], QPalette.Button: p["ctrl"],
        QPalette.ButtonText: p["text"], QPalette.ToolTipBase: p["ctrl"],
        QPalette.ToolTipText: p["text"], QPalette.Highlight: p["accent"],
        QPalette.HighlightedText: "#ffffff", QPalette.PlaceholderText: p["disabled"],
        QPalette.BrightText: "#ffffff", QPalette.Link: p["accent"],
    }
    for role, colour in roles.items():
        qp.setColor(role, QColor(colour))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        qp.setColor(QPalette.Disabled, role, QColor(p["disabled"]))
    return qp
