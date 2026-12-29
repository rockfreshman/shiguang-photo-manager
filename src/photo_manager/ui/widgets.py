"""可复用的自绘控件：流式布局、圆角图片框、星级评分、空状态。"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QLayout,
    QLayoutItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme


class FlowLayout(QLayout):
    """自动换行的流式布局，用于标签 / 书籍胶囊。"""

    def __init__(self, parent: QWidget | None = None, h_spacing: int = 6, v_spacing: int = 6):
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h = h_spacing
        self._v = v_spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def clear(self) -> None:
        while self._items:
            item = self._items.pop()
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        left = rect.x() + margins.left()
        top = rect.y() + margins.top()
        right = rect.right() - margins.right()
        x = left
        y = top
        line_height = 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > right + 1 and line_height > 0:
                x = left
                y += line_height + self._v
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._h
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class ImageBox(QWidget):
    """圆角背景的图片展示框，按比例居中绘制，不拉伸。"""

    def __init__(self, parent: QWidget | None = None, radius: int = 12, bg: str = "#F0E9DE",
                 placeholder: str = "", min_height: int = 120):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._placeholder = placeholder
        self._radius = radius
        self._bg = QColor(bg)
        self.setMinimumHeight(min_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap if (pixmap is not None and not pixmap.isNull()) else None
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self._pixmap = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(path, self._bg)
        if self._pixmap is not None:
            painter.save()
            painter.setClipPath(path)
            area = self.rect()
            scaled = self._pixmap.scaled(
                area.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = area.x() + (area.width() - scaled.width()) // 2
            y = area.y() + (area.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            painter.restore()
        elif self._placeholder:
            painter.setPen(QColor(theme.MUTED))
            font = painter.font()
            font.setPixelSize(12)
            painter.setFont(font)
            painter.drawText(self.rect().adjusted(12, 12, -12, -12), Qt.AlignmentFlag.AlignCenter,
                             self._placeholder)
        painter.end()


class StarRating(QWidget):
    """5 颗星：悬停预览，点击发出 ratingClicked(1..5)。"""

    ratingClicked = Signal(int)

    def __init__(self, parent: QWidget | None = None, star_size: int = 20, interactive: bool = True):
        super().__init__(parent)
        self._rating = 0
        self._hover = 0
        self._star = star_size
        self._cell = star_size + 4
        self._interactive = interactive
        self.setMouseTracking(interactive)
        self.setFixedSize(self._cell * 5, star_size + 10)
        if interactive:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def rating(self) -> int:
        return self._rating

    def set_rating(self, value: int) -> None:
        self._rating = max(0, min(5, int(value)))
        self._hover = 0
        self.update()

    def _index_at(self, x: float) -> int:
        return max(1, min(5, int(x // self._cell) + 1))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._interactive:
            return
        idx = self._index_at(event.position().x())
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover:
            self._hover = 0
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._interactive or event.button() != Qt.MouseButton.LeftButton:
            return
        self.ratingClicked.emit(self._index_at(event.position().x()))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont("Segoe UI Symbol")
        font.setPixelSize(self._star)
        painter.setFont(font)
        shown = self._hover if self._hover else self._rating
        for i in range(5):
            rect = QRect(i * self._cell, 0, self._cell, self.height())
            if i < shown:
                color = QColor("#E4A63A") if (self._hover and i >= self._rating) else QColor(theme.STAR)
            else:
                color = QColor("#C9B8A2")
            painter.setPen(color)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "★")
        painter.end()


class EmptyIcon(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._mode = "welcome"
        self.setFixedSize(148, 120)

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        dim = self._mode == "filtered"
        c1 = QColor("#F1E6D6") if not dim else QColor("#EFE7DB")
        c2 = QColor("#FFFDF8") if not dim else QColor("#FAF5ED")
        edge = QColor("#DCC9B1") if not dim else QColor("#E2D6C6")

        # 卡片下方的柔和投影
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(112, 82, 48, 22))
        p.drawEllipse(QRectF(w / 2 - 50, h / 2 + 22, 100, 20))

        # 后面一张倾斜的卡片
        p.save()
        p.translate(w / 2, h / 2 + 2)
        p.rotate(-9)
        p.setPen(QPen(edge, 1))
        p.setBrush(QBrush(c1))
        p.drawRoundedRect(QRectF(-37, -31, 74, 62), 10, 10)
        p.restore()

        # 前面一张卡片
        p.save()
        p.translate(w / 2, h / 2 + 4)
        p.rotate(5)
        p.setPen(QPen(edge, 1.2))
        p.setBrush(QBrush(c2))
        p.drawRoundedRect(QRectF(-39, -33, 78, 66), 10, 10)
        # 太阳
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT) if not dim else QColor("#C9A48F"))
        p.drawEllipse(QPointF(19, -15), 7.5, 7.5)
        # 山峦
        path = QPainterPath()
        path.addRoundedRect(QRectF(-39, -33, 78, 66), 10, 10)
        p.save()
        p.setClipPath(path)
        p.setBrush(QColor("#E8CCAD") if not dim else QColor("#E3D3C1"))
        poly = QPolygonF([QPointF(-42, 33), QPointF(-10, 2), QPointF(7, 18), QPointF(22, 6), QPointF(46, 33)])
        p.drawPolygon(poly)
        p.setBrush(QColor("#D6A27C") if not dim else QColor("#D7C1AC"))
        poly2 = QPolygonF([QPointF(-15, 36), QPointF(12, 16), QPointF(30, 30), QPointF(40, 24), QPointF(48, 36)])
        p.drawPolygon(poly2)
        p.restore()
        p.restore()

        # 小星点
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT) if not dim else QColor("#C8B29B"))
        for cx, cy, r in ((w - 20, 22, 3.2), (22, 28, 2.0), (w - 34, 40, 1.6)):
            p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()


class EmptyState(QWidget):
    """照片网格无内容时的占位页。"""

    actionClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.mode = "welcome"
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(0)
        layout.setContentsMargins(32, 24, 32, 60)
        self.icon = EmptyIcon(self)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(10)
        self.title = QLabelFactory("emptyTitle", self)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 显式换行 + 不启用 wordWrap：避免 Qt 对字体较大的自动换行标签高度估算不足而裁切
        self.title.setWordWrap(False)
        layout.addWidget(self.title, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(10)
        self.desc = QLabelFactory("emptyDesc", self)
        self.desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc.setWordWrap(True)
        self.desc.setFixedWidth(560)
        layout.addWidget(self.desc, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(22)
        self.button = QPushButton("选择文件夹导入", self)
        self.button.setObjectName("primaryButton")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setMinimumWidth(170)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(14)
        self.hint = QLabelFactory("emptyHint", self)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignHCenter)
        self.button.clicked.connect(self.actionClicked.emit)

    def set_state(self, mode: str, title: str, desc: str, button: str, hint: str = "") -> None:
        self.mode = mode
        self.icon.set_mode("filtered" if mode == "filtered" else "welcome")
        self.title.setText(title)
        self.desc.setText(desc)
        self.button.setText(button)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))


def QLabelFactory(object_name: str, parent: QWidget | None = None):  # noqa: N802
    """带 objectName 的 QLabel 小工厂（供 QSS 选择）。"""
    from PySide6.QtWidgets import QLabel
    label = QLabel(parent)
    label.setObjectName(object_name)
    return label


def rounded_pixmap(pixmap: QPixmap, size: QSize, radius: int = 0) -> QPixmap:
    """把任意图片缩放为 fit 尺寸（可带圆角），供图标类需求使用。"""
    scaled = pixmap.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    if radius <= 0:
        return scaled
    out = QPixmap(scaled.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, scaled)
    p.end()
    return out


class GalleryPane(QWidget):
    """主内容区的「画廊墙面」：暖纸渐变 + 柔和光晕 + 极淡纸纹。

    仅负责背景绘制；内部仍是普通的网格与标题，不改变任何交互。
    """

    _grain: QPixmap | None = None

    @classmethod
    def _paper_grain(cls) -> QPixmap:
        if cls._grain is not None:
            return cls._grain
        rng = random.Random(23)
        img = QImage(160, 160, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        for y in range(160):
            for x in range(160):
                r = rng.random()
                if r < 0.055:
                    img.setPixelColor(x, y, QColor(110, 82, 52, rng.randint(7, 15)))
                elif r < 0.105:
                    img.setPixelColor(x, y, QColor(255, 252, 245, rng.randint(14, 28)))
        cls._grain = QPixmap.fromImage(img)
        return cls._grain

    @staticmethod
    def _glow(painter: QPainter, cx: float, cy: float, rx: float, ry: float, color: QColor, alpha: int) -> None:
        """绘制一团边缘完全融化在纸里的椭圆柔光。"""
        painter.save()
        painter.translate(cx, cy)
        painter.scale(1.0, ry / max(rx, 1.0))
        grad = QRadialGradient(QPointF(0, 0), rx)
        c0 = QColor(color)
        c0.setAlpha(alpha)
        c1 = QColor(color)
        c1.setAlpha(int(alpha * 0.66))
        c2 = QColor(color)
        c2.setAlpha(int(alpha * 0.26))
        c3 = QColor(color)
        c3.setAlpha(0)
        grad.setColorAt(0.0, c0)
        grad.setColorAt(0.38, c1)
        grad.setColorAt(0.72, c2)
        grad.setColorAt(1.0, c3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(QPointF(0, 0), rx, rx)
        painter.restore()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        rect = QRectF(0, 0, w, h)
        base = QLinearGradient(0, 0, w * 0.42, h)
        base.setColorAt(0.0, QColor(theme.PAPER_TOP))
        base.setColorAt(0.52, QColor(theme.PAPER_MID))
        base.setColorAt(1.0, QColor(theme.PAPER_BOTTOM))
        painter.fillRect(rect, base)
        big = max(w, h)
        # 右上：像午后的暖阳照进画廊
        self._glow(painter, w * 0.90, h * 0.00, big * 0.56, big * 0.40, QColor(255, 198, 138), 118)
        # 左下：一点鼠尾草绿，给暖色底一点呼吸
        self._glow(painter, w * 0.02, h * 0.78, big * 0.44, big * 0.32, QColor(186, 204, 174), 82)
        # 底部：蜜桃色余晖
        self._glow(painter, w * 0.62, h * 1.04, big * 0.48, big * 0.30, QColor(242, 186, 142), 72)
        # 中上：柔白提亮，避免背景发闷
        self._glow(painter, w * 0.40, h * 0.10, big * 0.34, big * 0.24, QColor(255, 250, 240), 120)
        # 极淡纸纹
        painter.setOpacity(0.55)
        painter.drawTiledPixmap(self.rect(), self._paper_grain())
        painter.end()
