"""PySide6 GUI in the shared Breeze-Dark look."""
from __future__ import annotations

import datetime as dt
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QSlider, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import __version__, config, core, state, style
from .breeze import Combo, PathField, apply_app_identity
from .i18n import t
from .video import VIDEO_EXT, VideoPreview
from .widgets import SegGroup

ACTIONS = {
    core.IDENTICAL: (core.DELETE, core.KEEP),
    core.SAME_CONTENT: (core.KEEP, core.DELETE, core.REPLACE, core.MOVE),
    core.CHANGED: (core.KEEP, core.MOVE, core.REPLACE, core.DELETE),
    core.UNIQUE: (core.MOVE, core.KEEP, core.DELETE),
}


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.2f} GB"


class Worker(QThread):
    progress = Signal(int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn
        self.cancelled = False

    def run(self):
        try:
            result = self._fn(self.progress.emit, lambda: self.cancelled)
        except core.Cancelled:
            self.failed.emit("")
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.done.emit(result)


def make_table(columns: int, stretch: tuple) -> QTableWidget:
    table = QTableWidget(0, columns)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(True)
    header = table.horizontalHeader()
    for i in range(columns):
        header.setSectionResizeMode(i, QHeaderView.Stretch if i in stretch else QHeaderView.ResizeToContents)
    return table


def cell(text: str, tip: str = "") -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setToolTip(tip or text)
    return item


class CompareDialog(QDialog):
    """Both files side by side: preview, size, date."""

    def __init__(self, parent, lang, item):
        super().__init__(parent)
        self.setWindowTitle(item.path.name)
        self.resize(900, 560)
        self.videos = []
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        for path in (item.path, item.match):
            col = QVBoxLayout()
            if path is None:
                col.addWidget(QLabel(t(lang, "no_match")), 1, Qt.AlignCenter)
            else:
                st = path.stat()
                info = QLabel(f"{path}\n{t(lang, 'size')}: {human_size(st.st_size)} ({st.st_size} B)\n"
                              f"{t(lang, 'modified')}: {dt.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}")
                info.setWordWrap(True)
                info.setTextInteractionFlags(Qt.TextSelectableByMouse)
                col.addWidget(info)
                if path.suffix.lower() in VIDEO_EXT:
                    video = VideoPreview(path, t(lang, "no_preview"))
                    self.videos.append(video)
                    col.addWidget(video, 1)
                else:
                    col.addWidget(self._preview(lang, path), 1)
                open_btn = QPushButton(path.name)
                open_btn.clicked.connect(lambda _=False, p=path: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent))))
                col.addWidget(open_btn)
            row.addLayout(col, 1)
        v.addLayout(row, 1)
        if self.videos:
            v.addLayout(self._video_controls(lang))
        close = QPushButton(t(lang, "close"))
        close.clicked.connect(self.accept)
        v.addWidget(close, 0, Qt.AlignRight)

    def _video_controls(self, lang):
        """One play button, slider and sound switch drive both videos."""
        bar = QHBoxLayout()
        play = QPushButton(t(lang, "pause"))
        slider = QSlider(Qt.Horizontal)
        sound = QPushButton(t(lang, "sound"))
        sound.setCheckable(True)

        def toggle():
            playing = play.text() == t(lang, "pause")
            for video in self.videos:
                video.player.pause() if playing else video.player.play()
            play.setText(t(lang, "play" if playing else "pause"))

        def seek(ms):
            for video in self.videos:
                video.player.setPosition(min(ms, video.player.duration()))

        def sync():
            slider.setMaximum(max(video.player.duration() for video in self.videos))
            if not slider.isSliderDown():
                slider.setValue(max(self.videos, key=lambda x: x.player.duration()).player.position())

        def mute(on):
            # only the first file is audible, two soundtracks would overlap
            self.videos[0].audio.setMuted(not on)

        play.clicked.connect(toggle)
        slider.sliderMoved.connect(seek)
        sound.toggled.connect(mute)
        for video in self.videos:
            video.changed.connect(sync)
        bar.addWidget(play)
        bar.addWidget(slider, 1)
        bar.addWidget(sound)
        return bar

    def done(self, result):
        for video in self.videos:
            video.release()
        super().done(result)

    @staticmethod
    def _preview(lang, path: Path) -> QWidget:
        ext = path.suffix.lower()
        if ext in core.IMAGE_EXT:
            reader = QImageReader(str(path))
            image = reader.read()
            if not image.isNull():
                label = QLabel()
                label.setAlignment(Qt.AlignCenter)
                label.setPixmap(QPixmap.fromImage(image).scaled(420, 380, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                return label
        if ext in core.TEXT_EXT:
            box = QPlainTextEdit()
            box.setObjectName("log")
            box.setReadOnly(True)
            with open(path, "rb") as fh:
                box.setPlainText(fh.read(100_000).decode("utf-8", "replace"))
            return box
        label = QLabel(t(lang, "no_preview"))
        label.setAlignment(Qt.AlignCenter)
        return label


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = config.load()
        self.lang = "en" if self.cfg["lang"] == "en" else "tr"
        self.theme = "light" if self.cfg["theme"] == "light" else "dark"
        self.index = None
        self.pairs: list = []
        self.items: list = []
        self.current = None          # selected Pair
        self.dups: list = []         # (extra copy, kept file)
        self.visible: list = []      # pairs shown after the % filter
        self.pinned = None           # shown even when the filter would hide it
        self.session = config.read_json("state.json")
        self.hashes = state.load_hashes()
        self.decisions = dict(self.session.get("decisions") or {})
        self.scanned_at = self.session.get("scanned_at", "")
        self._restoring = True
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(600)
        self.save_timer.timeout.connect(self.save_session)
        self.worker = None
        self._texts = []             # (setter, key)
        self._status = ("ready", {})
        self.apply_theme()
        self._build()
        self.retranslate()
        self.resize(1180, 860)
        self.restore_session()

    # ------------------------------------------------------------------ build
    def _tx(self, widget, key):
        self._texts.append((widget.setText, key))
        return widget

    def _button(self, key, slot, action=False):
        b = self._tx(QPushButton(), key)
        b.setCursor(Qt.PointingHandCursor)
        if action:
            b.setProperty("role", "action")
        b.clicked.connect(lambda _=False: slot())
        return b

    def _bold(self, key):
        label = self._tx(QLabel(), key)
        label.setObjectName("bold")
        return label

    def _build(self):
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 10, 18, 10)
        title = QLabel("Folder Merger")
        title.setObjectName("title")
        version = QLabel(f"v{__version__}")
        version.setObjectName("version")
        hl.addWidget(title)
        hl.addWidget(version, 0, Qt.AlignBottom)
        hl.addStretch(1)
        self.lang_seg = SegGroup(2)
        self.lang_seg.setLabels(["TR", "EN"])
        self.lang_seg.setIndex(1 if self.lang == "en" else 0)
        self.lang_seg.changed.connect(self.set_lang)
        self.theme_seg = SegGroup(2)
        self.theme_seg.setIndex(1 if self.theme == "light" else 0)
        self.theme_seg.changed.connect(self.set_theme)
        hl.addWidget(self.lang_seg)
        hl.addSpacing(8)
        hl.addWidget(self.theme_seg)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(0)
        side = QWidget()
        side.setFixedWidth(180)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 10, 0, 10)
        sl.setSpacing(0)
        self.nav = QButtonGroup(self)
        for i, key in enumerate(("nav_pairs", "nav_dups", "nav_log")):
            b = self._tx(QPushButton(), key)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.PointingHandCursor)
            self.nav.addButton(b, i)
            sl.addWidget(b)
        sl.addStretch(1)
        vline = QFrame()
        vline.setObjectName("vline")

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 14, 18, 14)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_pairs())
        self.stack.addWidget(self._page_dups())
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.stack.addWidget(self.log)
        self.nav.idClicked.connect(self.stack.setCurrentIndex)
        self.nav.idClicked.connect(lambda _i: self.schedule_save())
        rl.addWidget(self.stack, 1)
        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("status")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.cancel_btn = self._button("cancel", self.cancel)
        self.cancel_btn.setEnabled(False)
        bottom.addWidget(self.status)
        bottom.addWidget(self.bar, 1)
        bottom.addWidget(self.cancel_btn)
        rl.addLayout(bottom)

        body.addWidget(side)
        body.addWidget(vline)
        body.addWidget(right, 1)
        outer.addLayout(body, 1)

    def _page_pairs(self):
        page = QWidget()
        page.setObjectName("page")
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self._bold("folder"))
        row = QHBoxLayout()
        self.path_field = PathField(
            self.cfg["folder"], lambda _s: None, lambda: self.cfg["history"],
            self._remember, self._forget, "", "", "", "")
        self.path_field.edit.returnPressed.connect(lambda: self.scan())
        row.addWidget(self.path_field, 1)
        self.scan_btn = self._button("scan", self.scan, action=True)
        row.addWidget(self.scan_btn)
        v.addLayout(row)

        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        head.addWidget(self._bold("pairs"))
        head.addStretch(1)
        self.bulk_btn = self._button("bulk", self.bulk)
        head.addWidget(self.bulk_btn)
        tv.addLayout(head)
        bar = QHBoxLayout()
        bar.addWidget(self._tx(QLabel(), "filter"))
        self.sliders, self.slider_labels = [], []
        for key, value in (("min", 0), ("max", 100)):
            bar.addSpacing(8)
            bar.addWidget(self._tx(QLabel(), key))
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(value)
            label = QLabel(f"%{value}")
            label.setObjectName("value")
            label.setMinimumWidth(40)
            self.sliders.append(slider)
            self.slider_labels.append(label)
            bar.addWidget(slider, 1)
            bar.addWidget(label)
        for n, slider in enumerate(self.sliders):
            slider.valueChanged.connect(lambda v, i=n: self.filter_changed(i, v))
        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        bar.addSpacing(8)
        bar.addWidget(self.count_label)
        tv.addLayout(bar)
        self.pair_table = make_table(4, (1, 2))
        self.pair_table.itemSelectionChanged.connect(self.pair_selected)
        tv.addWidget(self.pair_table)
        low = QWidget()
        lv = QVBoxLayout(low)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self._bold("files"))
        self.file_table = make_table(4, (0, 2))
        self.file_table.itemDoubleClicked.connect(lambda _i: self.compare())
        lv.addWidget(self.file_table)
        buttons = QHBoxLayout()
        self.pair_buttons = [
            self._button("swap", self.swap), self._button("compare", self.compare),
            self._button("open_s", lambda: self.open_folder("source")),
            self._button("open_t", lambda: self.open_folder("target")),
            self._button("del_same", self.mark_same),
        ]
        for b in self.pair_buttons:
            buttons.addWidget(b)
        buttons.addStretch(1)
        self.apply_btn = self._button("apply", self.apply, action=True)
        buttons.addWidget(self.apply_btn)
        lv.addLayout(buttons)
        split.addWidget(top)
        split.addWidget(low)
        split.setSizes([260, 340])
        v.addWidget(split, 1)
        return page

    def _page_dups(self):
        page = QWidget()
        page.setObjectName("page")
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self._bold("dup_title"))
        self.dup_table = make_table(3, (0, 1, 2))
        self.dup_table.itemChanged.connect(lambda _i: self.schedule_save())
        v.addWidget(self.dup_table, 1)
        self.dup_btn = self._button("del_dups", self.delete_dups, action=True)
        v.addWidget(self.dup_btn, 0, Qt.AlignRight)
        return page

    # --------------------------------------------------------------- settings
    def retranslate(self):
        for setter, key in self._texts:
            setter(t(self.lang, key))
        self.path_field.browse.setText(t(self.lang, "browse"))
        self.path_field.edit.arrow.setToolTip(t(self.lang, "recent"))
        self.path_field._empty_text = t(self.lang, "no_recent")
        self.path_field._dialog_title = t(self.lang, "folder")
        self.theme_seg.setLabels([t(self.lang, "dark"), t(self.lang, "light")])
        self.pair_table.setHorizontalHeaderLabels([t(self.lang, k) for k in ("c_ratio", "c_source", "c_target", "c_left")])
        self.file_table.setHorizontalHeaderLabels([t(self.lang, k) for k in ("c_file", "c_state", "c_match", "c_action")])
        self.dup_table.setHorizontalHeaderLabels([t(self.lang, k) for k in ("c_dup", "c_keeps", "c_folder")])
        self.set_status(*self._status[:1], **self._status[1])
        self.show_pairs(keep=self.current)
        self.show_items()

    def set_lang(self, i):
        self.lang = ("tr", "en")[i]
        self.retranslate()
        self.save()

    def set_theme(self, i):
        self.theme = ("dark", "light")[i]
        self.apply_theme()
        self.save()

    def apply_theme(self):
        app = QApplication.instance()
        qss = style.full_qss(self.theme)
        app.setPalette(style.make_palette())
        app.setStyleSheet(qss)

    def folder(self) -> str:
        return self.path_field.text().strip().strip('"')

    def save(self):
        self.cfg.update(folder=self.folder(), lang=self.lang, theme=self.theme)
        config.save(self.cfg)

    def _remember(self, folder):
        self.cfg["history"] = [folder, *(f for f in self.cfg["history"] if f != folder)][:12]
        self.save()

    def _forget(self, folder):
        self.cfg["history"] = [f for f in self.cfg["history"] if f != folder]
        self.save()

    # ---------------------------------------------------------------- session
    def filter_changed(self, which, value):
        low, high = self.sliders
        if low.value() > high.value():          # keep min <= max
            (high if which == 0 else low).setValue(value)
        for slider, label in zip(self.sliders, self.slider_labels):
            label.setText(f"%{slider.value()}")
        if self._restoring:
            return
        self.pinned = None
        self.show_pairs(keep=self.current)
        if self.current not in self.visible:
            self.current, self.items = None, []
            self.show_items()
        self.schedule_save()

    def schedule_save(self):
        if not self._restoring:
            self.save_timer.start()

    def save_session(self):
        if self.current and self.items:
            self.decisions[state.pair_key(self.current)] = state.remember(self.items)
        known = {state.pair_key(p) for p in self.pairs}
        self.decisions = {k: v for k, v in self.decisions.items() if k in known}
        unticked = [str(extra) for r, (extra, _k) in enumerate(self.dups)
                    if self.dup_table.item(r, 0) and self.dup_table.item(r, 0).checkState() != Qt.Checked]
        config.write_json("state.json", {
            "folder": str(self.index.roots[0]) if self.index and self.index.roots else "",
            "scanned_at": self.scanned_at,
            "pairs": state.pairs_to_json(self.pairs),
            "dups": [[str(a), str(b)] for a, b in self.dups],
            "unticked": unticked,
            "decisions": self.decisions,
            "current": state.pair_key(self.current) if self.current else "",
            "filter": [s.value() for s in self.sliders],
            "page": self.stack.currentIndex(),
            "geometry": bytes(self.saveGeometry().toBase64()).decode("ascii"),
        })

    def restore_session(self):
        s = self.session
        try:
            if s.get("geometry"):
                self.restoreGeometry(QByteArray.fromBase64(s["geometry"].encode("ascii")))
            low, high = s.get("filter", [0, 100])
            self.sliders[1].setValue(int(high))
            self.sliders[0].setValue(int(low))
            page = int(s.get("page", 0))
            if self.nav.button(page):
                self.nav.button(page).setChecked(True)
                self.stack.setCurrentIndex(page)
            folder = s.get("folder", "")
            if folder and Path(folder).is_dir():
                self.index = core.Index([Path(folder)], hashes=self.hashes)
                self.pairs = state.pairs_from_json(s.get("pairs", []))
                self.dups = [(Path(a), Path(b)) for a, b in s.get("dups", [])
                             if Path(a).is_file() and Path(b).is_file()]
                self.show_dups(set(s.get("unticked", [])))
        except (TypeError, ValueError, AttributeError) as exc:
            self.write_log(f"state.json: {exc}")
        previous = config.log_tail()
        if previous:
            self.log.setPlainText(previous)
        self._restoring = False
        current = next((p for p in self.pairs if state.pair_key(p) == s.get("current")), None)
        self.pinned = current
        self.show_pairs(keep=current)
        if self.index:
            self.set_status("restored", date=self.scanned_at, pairs=len(self.pairs))
        if current:
            self.load_pair(current)
        if not config.writable():
            QTimer.singleShot(0, lambda: QMessageBox.warning(
                self, "Folder Merger", t(self.lang, "readonly", path=config.app_dir())))

    # ------------------------------------------------------------------- work
    def set_status(self, key, **kw):
        self._status = (key, kw)
        self.status.setText(t(self.lang, key, **kw))

    def write_log(self, text):
        self.log.appendPlainText(config.append_log(text))

    def set_busy(self, busy):
        for w in (self.scan_btn, self.path_field, self.bulk_btn, self.apply_btn,
                  self.dup_btn, self.pair_table, self.file_table, self.dup_table, *self.pair_buttons):
            w.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)

    def start(self, fn, done, status):
        if self.worker:
            return
        self.set_busy(True)
        self.set_status(status)
        self.bar.setValue(0)
        self.worker = Worker(fn, self)
        self.worker.progress.connect(self.bar.setValue)

        def finish(ok, value):
            self.worker.wait()
            self.worker = None
            self.set_busy(False)
            state.save_hashes(self.hashes)
            if ok:
                self.bar.setValue(100)
                done(value)
            else:
                self.set_status("cancelled")
                if value:
                    self.write_log(value)
                    QMessageBox.warning(self, "Folder Merger", value)

        self.worker.done.connect(lambda r: finish(True, r))
        self.worker.failed.connect(lambda m: finish(False, m))
        self.worker.start()

    def cancel(self):
        if self.worker:
            self.worker.cancelled = True

    def scan(self, then=None):
        folder = self.folder()
        if not folder or not Path(folder).is_dir():
            QMessageBox.information(self, "Folder Merger", t(self.lang, "need_folder"))
            return
        self._remember(folder)
        roots = [folder]
        self.save_session()
        hashes = self.hashes

        def job(progress, cancel):
            index = core.scan(roots, cancel)
            index.hashes = hashes             # unchanged files are not re-read
            groups = core.duplicate_groups(index, progress, cancel)
            return index, groups, core.find_pairs(index, groups, cancel)

        def done(result):
            self.index, groups, self.pairs = result
            self.dups = []
            for group in groups:
                by_dir = {}
                for f in group:
                    by_dir.setdefault(f.parent, []).append(f)
                for files in by_dir.values():
                    files.sort(key=lambda f: (core.norm_name(f.stem) != f.stem.casefold(), len(f.name), f.name))
                    self.dups += [(extra, files[0]) for extra in files[1:]]
            for err in self.index.errors:
                self.write_log(err)
            self.current, self.items, self.pinned = None, [], None
            self.show_pairs()
            self.show_items()
            self.show_dups()
            self.scanned_at = f"{dt.datetime.now():%Y-%m-%d %H:%M}"
            seen = {f for files in self.index.files.values() for f in files}
            for old_path in [p for p in self.hashes
                             if self.index.roots[0] in p.parents and p not in seen]:
                del self.hashes[old_path]
            state.save_hashes(self.hashes)
            self.set_status("scanned", pairs=len(self.pairs), dups=len(self.dups))
            self.write_log(f"{folder}: {t(self.lang, 'scanned', pairs=len(self.pairs), dups=len(self.dups))}")
            self.save_session()
            if then:
                then()

        self.start(job, done, "scanning")

    # ------------------------------------------------------------------ pairs
    def show_pairs(self, keep=None):
        low, high = (x.value() for x in self.sliders)
        self.visible = [p for p in self.pairs if low <= int(p.ratio * 100) <= high or p is self.pinned]
        table = self.pair_table
        table.blockSignals(True)
        table.setRowCount(len(self.visible))
        for r, p in enumerate(self.visible):
            ratio = f"{p.identical}/{p.total}  %{int(p.ratio * 100)}"
            if p.by_name:
                ratio += f"  ({t(self.lang, 'by_name')})"
            table.setItem(r, 0, cell(ratio))
            table.setItem(r, 1, cell(str(p.source)))
            table.setItem(r, 2, cell(str(p.target)))
            table.setItem(r, 3, cell(str(p.total - p.identical)))
        table.clearSelection()
        if keep in self.visible:
            table.selectRow(self.visible.index(keep))
        table.blockSignals(False)
        self.count_label.setText(f"{len(self.visible)} / {len(self.pairs)}")

    def pair_selected(self):
        rows = self.pair_table.selectionModel().selectedRows()
        if rows:
            self.load_pair(self.visible[rows[0].row()])

    def load_pair(self, pair, then=None):
        if self.current and self.items:
            self.decisions[state.pair_key(self.current)] = state.remember(self.items)
        self.current, self.items = pair, []
        self.show_items()

        def done(items):
            state.restore(items, self.decisions.get(state.pair_key(pair), {}), ACTIONS)
            self.items = items
            self.show_items()
            self.set_status("ready")
            self.schedule_save()
            if then:
                then()

        self.start(lambda _p, _c: core.build_plan(pair.source, pair.target, self.index), done, "working")

    def show_items(self):
        table = self.file_table
        table.setRowCount(0)
        table.setRowCount(len(self.items))
        for r, item in enumerate(self.items):
            state = t(self.lang, f"s_{item.state}")
            if item.reason and item.reason != "bytes":
                state += f": {t(self.lang, 'r_' + item.reason)}"
            table.setItem(r, 0, cell(str(item.rel), str(item.path)))
            table.setItem(r, 1, cell(state))
            match = str(item.match.relative_to(self.current.target)) if item.match else "—"
            table.setItem(r, 2, cell(match, str(item.match or "")))
            combo = Combo()
            for action in ACTIONS[item.state]:
                combo.addItem(t(self.lang, f"a_{action}"), action)
            combo.setCurrentIndex(max(0, combo.findData(item.action)))
            combo.currentIndexChanged.connect(lambda _i, c=combo, it=item: self.choose(it, c.currentData()))
            table.setCellWidget(r, 3, combo)
        table.resizeColumnToContents(3)

    def choose(self, item, action):
        item.action = action
        self.schedule_save()

    def swap(self):
        if self.current:
            p = self.current
            new = core.pair_from_disk(p.target, p.source, self.hashes, p.by_name)
            self.pairs[self.pairs.index(p)] = new
            self.current, self.items, self.pinned = None, [], new
            self.show_pairs(keep=new)
            self.load_pair(new)

    def compare(self):
        row = self.file_table.currentRow()
        if 0 <= row < len(self.items):
            try:
                dialog = CompareDialog(self, self.lang, self.items[row])
                dialog.exec()
                dialog.deleteLater()
            except OSError as exc:
                self.write_log(str(exc))

    def open_folder(self, side):
        if self.current:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(getattr(self.current, side))))

    def mark_same(self):
        for item in self.items:
            if item.state == core.SAME_CONTENT:
                item.action = core.DELETE
        self.show_items()
        self.schedule_save()

    def ask(self, text) -> bool:
        return QMessageBox.question(self, "Folder Merger", text) == QMessageBox.Yes

    def report(self, results):
        total = {k: sum(r[k] for r in results) for k in ("deleted", "moved", "replaced", "dirs")}
        errors = [e for r in results for e in r["errors"]]
        for e in errors:
            self.write_log(e)
        text = t(self.lang, "done", errors=len(errors), **total)
        self.write_log(text)
        return text, errors

    def apply(self):
        pair, items = self.current, self.items
        if not pair or not items:
            return
        counts = {a: sum(i.action == a for i in items) for a in (core.DELETE, core.MOVE, core.REPLACE, core.KEEP)}
        if not self.ask(t(self.lang, "confirm", source=pair.source, target=pair.target, **counts)):
            return
        roots = self.index.roots

        def done(result):
            _text, errors = self.report([result])
            if errors:
                QMessageBox.warning(self, "Folder Merger", t(self.lang, "errors"))
            self.scan(then=lambda: self.leftovers(pair))

        self.start(lambda p, c: core.apply_plan(pair.source, pair.target, items, roots, progress=p, cancel=c),
                   done, "working")

    def leftovers(self, old):
        """Files still in the emptied folder: tell the user and show them again."""
        if not old.source.is_dir() or not old.target.is_dir():
            return
        files = [f for f in sorted(old.source.rglob("*")) if f.is_file() and f.name.lower() not in core.JUNK]
        if not files:
            return
        pair = core.pair_from_disk(old.source, old.target, self.hashes)
        self.pinned = pair
        self.pairs = [p for p in self.pairs if {p.source, p.target} != {old.source, old.target}]
        self.pairs.insert(0, pair)
        self.show_pairs(keep=pair)
        names = "\n".join(str(f.relative_to(old.source)) for f in files[:15])
        if len(files) > 15:
            names += "\n…"
        self.load_pair(pair, then=lambda: QMessageBox.information(
            self, "Folder Merger", t(self.lang, "leftover", source=old.source, n=len(files), list=names)))

    def bulk(self):
        full = [p for p in self.visible if p.identical == p.total]
        if not full:
            QMessageBox.information(self, "Folder Merger", t(self.lang, "bulk_none"))
            return
        listing = "\n".join(f"{p.source}  →  {p.target}" for p in full[:15]) + ("\n…" if len(full) > 15 else "")
        if not self.ask(t(self.lang, "bulk_confirm", n=len(full), list=listing)):
            return
        index = self.index

        def job(progress, cancel):
            results = []
            for n, pair in enumerate(full, 1):
                if cancel():
                    break
                # re-read from disk: an earlier step may have emptied one side
                if pair.source.is_dir() and pair.target.is_dir():
                    items = core.build_plan(pair.source, pair.target, index)
                    if items and all(i.state == core.IDENTICAL for i in items):
                        results.append(core.apply_plan(pair.source, pair.target, items, index.roots, cancel=cancel))
                progress(int(n * 100 / len(full)))
            return results

        def done(results):
            text, errors = self.report(results)
            QMessageBox.information(self, "Folder Merger", text)
            self.scan()

        self.start(job, done, "working")

    # ------------------------------------------------------------- duplicates
    def show_dups(self, unticked=frozenset()):
        self.dup_table.blockSignals(True)
        self.dup_table.setRowCount(len(self.dups))
        for r, (extra, kept) in enumerate(self.dups):
            first = cell(extra.name, str(extra))
            first.setFlags(first.flags() | Qt.ItemIsUserCheckable)
            first.setCheckState(Qt.Unchecked if str(extra) in unticked else Qt.Checked)
            self.dup_table.setItem(r, 0, first)
            self.dup_table.setItem(r, 1, cell(kept.name, str(kept)))
            self.dup_table.setItem(r, 2, cell(str(extra.parent)))
        self.dup_table.blockSignals(False)

    def delete_dups(self):
        chosen = [core.Item(extra, Path(extra.name), core.IDENTICAL, kept, "bytes", core.DELETE)
                  for r, (extra, kept) in enumerate(self.dups)
                  if self.dup_table.item(r, 0).checkState() == Qt.Checked]
        if not chosen or not self.ask(f"{t(self.lang, 'a_delete')}: {len(chosen)}?"):
            return
        roots = self.index.roots

        def job(progress, cancel):
            return [core.apply_plan(i.path.parent, i.path.parent, [i], roots, cancel=cancel) for i in chosen]

        def done(results):
            self.report(results)
            self.scan()

        self.start(job, done, "working")

    def closeEvent(self, event):
        if self.worker:
            self.worker.cancelled = True
            self.worker.wait()
        self.save_timer.stop()
        self.save()
        self.save_session()
        state.save_hashes(self.hashes)
        event.accept()


def _log_uncaught(kind, value, tb):
    config.append_log("".join(traceback.format_exception(kind, value, tb)))
    if sys.__stderr__:
        sys.__excepthook__(kind, value, tb)


def run():
    sys.excepthook = _log_uncaught
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    apply_app_identity(app, "folder-merger", "Folder Merger")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
