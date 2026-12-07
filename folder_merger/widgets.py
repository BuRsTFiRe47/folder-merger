"""Small widgets in the Breeze style (segmented buttons, date edit)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QButtonGroup, QDateEdit, QHBoxLayout, QPushButton, QWidget

from .breeze import _chevron, pal


class SegGroup(QWidget):
    """Exclusive segmented buttons (non-dropdown choice), uses the
    seg / segL / segR styles from breeze.py."""

    changed = Signal(int)

    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons = []
        for i in range(count):
            b = QPushButton()
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setObjectName("segL" if i == 0 else "segR" if i == count - 1 else "seg")
            self._group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        self._group.idClicked.connect(self.changed)

    def setLabels(self, labels):
        for b, text in zip(self.buttons, labels):
            b.setText(text)

    def setIndex(self, i: int):
        if 0 <= i < len(self.buttons):
            self.buttons[i].setChecked(True)

    def index(self) -> int:
        return self._group.checkedId()


class DateEdit(QDateEdit):
    """QDateEdit with the same thin chevron as breeze.Combo."""

    def __init__(self):
        super().__init__()
        self.setCalendarPopup(True)
        self.setDisplayFormat("yyyy-MM-dd")
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _chevron(p, self.width() - 15, self.height() / 2, 4.5,
                 pal()["text"] if self.isEnabled() else pal()["disabled"])
