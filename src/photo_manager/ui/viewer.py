"""全屏大图查看器：左右切换、滚轮翻页、Esc 关闭。"""
from __future__ import annotations

import warnings

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QToolButton, QWidget

from ..domain import rules
from ..domain.models import Photo
from .workers import ImageProvider


class ViewerCanvas(QWidget):
    clicked = Signal(int)  # -1 上一张 / +1 下一张

    def __init__(self, provider: ImageProvider, parent: QWidget | None = None):
        super().__init__(parent)
        self.provider = provider
        self._photo: Photo | None = None
        self._pixmap = None
        self._status = ""
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.provider.ready.connect(self._on_ready)

    def set_photo(self, photo: Photo | None) -> None:
        self._photo = photo
        self._pixmap = None
        if photo is None:
            self._status = ""
            self.update()
            return
        if photo.missing:
            self._status = "原文件缺失"
            self.update()
            return
        pm = self.provider.cached(photo.thumb_key)
        if pm is not None:
            self._pixmap = pm
            self._status = ""
            self.update()
            return
        self._status = "正在载入…"
        self.update()
        self.provider.request(photo)
        if self.provider.failed(photo.thumb_key):
            self._status = "无法载入预览"
            self.update()

    def _on_ready(self, key: str) -> None:
        if self._photo is None or key != self._photo.thumb_key:
            return
        pm = self.provider.cached(key)
        if pm is not None:
            self._pixmap = pm
            self._status = ""
            self.update()
        elif self.provider.failed(key):
            self._status = "无法载入预览"
            self.update()

    def disconnect(self) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.provider.ready.disconnect(self._on_ready)
        except (RuntimeError, TypeError):
            pass

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#12100D"))
        if self._pixmap is not None:
            area = self.rect().adjusted(84, 64, -84, -68)
            if area.width() < 80 or area.height() < 80:
                area = self.rect()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            scaled = self._pixmap.scaled(
                area.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = area.x() + (area.width() - scaled.width()) // 2
            y = area.y() + (area.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        elif self._status:
            painter.setPen(QColor("#9A8D7D"))
            font = QFont("Microsoft YaHei UI")
            font.setPixelSize(14)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._status)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if event.position().x() < self.width() * 0.28:
                self.clicked.emit(-1)
            elif event.position().x() > self.width() * 0.72:
                self.clicked.emit(1)
        super().mousePressEvent(event)


class PhotoViewer(QDialog):
    def __init__(self, photos: list[Photo], start_index: int, provider: ImageProvider, parent=None):
        super().__init__(parent)
        self.setObjectName("photoViewer")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setModal(True)
        self._photos = list(photos)
        self._index = max(0, min(start_index, len(self._photos) - 1))
        self._provider = provider
        self.setWindowTitle("查看照片")
        if parent is not None:
            self.resize(max(960, int(parent.width() * 0.94)), max(640, int(parent.height() * 0.92)))
        else:
            self.resize(1280, 820)
        self._canvas = ViewerCanvas(provider, self)
        self._canvas.clicked.connect(self._go)

        self._title = QLabel(self)
        self._title.setObjectName("viewerTitle")
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._info = QLabel(self)
        self._info.setObjectName("viewerInfo")
        self._info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._info.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._hint = QLabel("← → 切换 · Esc 关闭", self)
        self._hint.setObjectName("viewerHint")
        self._hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._close = QToolButton(self)
        self._close.setObjectName("viewerClose")
        self._close.setText("✕")
        self._close.setFixedSize(36, 36)
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setToolTip("关闭（Esc）")
        self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close.clicked.connect(self.accept)

        self._prev = QPushButton("‹", self)
        self._next = QPushButton("›", self)
        for btn in (self._prev, self._next):
            btn.setObjectName("viewerNav")
            btn.setFixedSize(52, 52)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._prev.setToolTip("上一张（←）")
        self._next.setToolTip("下一张（→）")
        self._prev.clicked.connect(lambda: self._go(-1))
        self._next.clicked.connect(lambda: self._go(1))
        multi = len(self._photos) > 1
        self._prev.setVisible(multi)
        self._next.setVisible(multi)
        self._update_info()

    def _update_info(self) -> None:
        if not self._photos:
            return
        photo = self._photos[self._index]
        self._canvas.set_photo(photo)
        self._title.setText(f"{photo.filename}     {self._index + 1} / {len(self._photos)}")
        parts = []
        camera = rules.format_camera(photo.camera_make, photo.camera_model)
        if camera != "—":
            parts.append(camera)
        for text in (rules.format_aperture(photo.aperture), photo.shutter or "", rules.format_iso(photo.iso)):
            if text and text != "—":
                parts.append(text)
        if photo.taken_at:
            parts.append(photo.taken_at[:16])
        self._info.setText("  ·  ".join(parts) if parts else photo.path)
        # 预取前后各一张，翻页更顺畅
        n = len(self._photos)
        if n > 1:
            self._provider.request(self._photos[(self._index + 1) % n])
            self._provider.request(self._photos[(self._index - 1) % n])

    def _go(self, delta: int) -> None:
        if len(self._photos) <= 1:
            return
        self._index = (self._index + delta) % len(self._photos)
        self._update_info()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        w, h = self.width(), self.height()
        self._canvas.setGeometry(0, 0, w, h)
        self._title.setGeometry(QRect(28, 18, max(120, w - 380), 32))
        self._hint.setGeometry(QRect(w - 340, 18, 260, 32))
        self._close.move(w - 56, 17)
        self._prev.move(16, h // 2 - 26)
        self._next.move(w - 68, h // 2 - 26)
        self._info.setGeometry(QRect(70, h - 46, w - 140, 26))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._canvas.setFocus()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_PageUp):
            self._go(-1)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            self._go(1)
        elif key == Qt.Key.Key_Home:
            self._index = 0
            self._update_info()
        elif key == Qt.Key.Key_End:
            self._index = len(self._photos) - 1
            self._update_info()
        elif key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        dy = event.angleDelta().y()
        if dy > 0:
            self._go(-1)
        elif dy < 0:
            self._go(1)
        event.accept()

    def done(self, result: int) -> None:
        self._canvas.disconnect()
        super().done(result)
