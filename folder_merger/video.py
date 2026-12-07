"""Video preview for the compare window. Frames are painted into a QLabel.
İnceleme penceresi için video önizleme."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".3gp"}


def clock(ms: int) -> str:
    s = max(0, ms) // 1000
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


class VideoPreview(QWidget):
    changed = Signal()      # position or duration changed

    def __init__(self, path: Path, error_text: str):
        super().__init__()
        self._last = 0.0
        self._size = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.screen = QLabel()
        self.screen.setAlignment(Qt.AlignCenter)
        self.screen.setMinimumSize(380, 260)
        self.info = QLabel()
        self.info.setObjectName("muted")
        v.addWidget(self.screen, 1)
        v.addWidget(self.info)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setMuted(True)
        self.sink = QVideoSink(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.sink)
        self.player.setLoops(QMediaPlayer.Infinite)
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.durationChanged.connect(self._update)
        self.player.positionChanged.connect(self._update)
        self.player.errorOccurred.connect(lambda _e, msg: self.screen.setText(f"{error_text}\n{msg}"))
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.play()

    def _frame(self, frame):
        now = time.monotonic()
        paused = self.player.playbackState() != QMediaPlayer.PlayingState
        if not paused and now - self._last < 1 / 20:     # keep two big videos light
            return
        image = frame.toImage()
        if image.isNull():
            return
        self._last = now
        size = f"{image.width()}×{image.height()}"
        if size != self._size:
            self._size = size
            self._update()
        self.screen.setPixmap(QPixmap.fromImage(image).scaled(
            self.screen.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _update(self, *_):
        self.info.setText(f"{self._size}   {clock(self.player.position())} / {clock(self.player.duration())}")
        self.changed.emit()

    def release(self):
        """Close the file, otherwise Windows will not let it be deleted."""
        self.player.stop()
        self.player.setSource(QUrl())
