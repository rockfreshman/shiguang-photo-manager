"""我的书架 —— 用户亲手分出的每一类，都是一本立在木架上的书。

交互：
- 单击选中一本书（右侧显示封面与操作）；双击或右键「打开这本书」进入书内照片。
- 鼠标悬停在书上时，封面右上角出现 ✎ 小按钮，可直接编辑封面；右键菜单亦可。
- 书本的“封面”完全由用户决定，不进行任何自动分类。
"""
from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..domain.models import Album
from ..services.library import Library
from . import theme
from .book_cover import (
    BOOK_ASPECT,
    BookCoverVisual,
    ResolvedCover,
    paint_book_with_shadow,
    resolve_book_cover,
)
from .widgets import EmptyIcon
from .workers import ImageProvider

BOOK_W = 140.0
BOOK_H = BOOK_W * BOOK_ASPECT
TOP_PAD = 14.0
SIDE_MARGIN = 28.0
GAP = 28.0
SHELF_THICK = 13.0
SEAT_OVERLAP = 3.0
ROW_GAP = 40.0
TOP_MARGIN = 18.0
BOTTOM_HINT = 46.0
HOVER_LIFT = 7.0
SELECT_LIFT = 2.0
ROW_H = TOP_PAD + BOOK_H + SEAT_OVERLAP + SHELF_THICK + ROW_GAP


def _wood_gradient(rect: QRectF) -> QLinearGradient:
    grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    grad.setColorAt(0.0, QColor("#EDCFA7"))
    grad.setColorAt(0.14, QColor("#D2A475"))
    grad.setColorAt(0.50, QColor("#B48252"))
    grad.setColorAt(0.86, QColor("#95673F"))
    grad.setColorAt(1.0, QColor("#7A5436"))
    return grad


class ShelfCanvas(QWidget):
    selectionRequested = Signal(int)
    openRequested = Signal(int)
    editCoverRequested = Signal(int)
    renameRequested = Signal(int)
    deleteRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("shelfCanvas")
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
        self._items: list[tuple[Album, BookCoverVisual]] = []
        self._selected_id: int | None = None
        self._hover_id: int | None = None
        self._rects: dict[int, QRectF] = {}
        self._row_shelf_y: list[float] = []
        self._total_height = 300
        self._cols = 4
        self._edit_rect: QRectF | None = None

    # ---------- 数据 ----------
    def set_items(self, items: list[tuple[Album, BookCoverVisual]], selected_id: int | None) -> None:
        self._items = list(items)
        self._selected_id = selected_id
        if self._hover_id not in {a.id for a, _ in self._items}:
            self._hover_id = None
        self._relayout(self.width() if self.width() > 20 else 800)
        self.update()

    def set_selected(self, album_id: int | None) -> None:
        self._selected_id = album_id
        self.update()

    # ---------- 布局 ----------
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(760, int(self._total_height))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, int(self._total_height))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        w = self.width()
        if w > 20:
            self._relayout(w)

    def _relayout(self, width: float) -> None:
        width = max(320.0, float(width))
        cols = max(1, int((width - 2 * SIDE_MARGIN + GAP) // (BOOK_W + GAP)))
        self._cols = cols
        self._rects = {}
        self._row_shelf_y = []
        if not self._items:
            self._total_height = 260
            self.updateGeometry()
            return
        rows = [self._items[i:i + cols] for i in range(0, len(self._items), cols)]
        for r, row in enumerate(rows):
            row_top = TOP_MARGIN + r * ROW_H
            shelf_y = row_top + TOP_PAD + BOOK_H
            self._row_shelf_y.append(shelf_y)
            n = len(row)
            row_w = n * BOOK_W + (n - 1) * GAP
            x0 = (width - row_w) / 2.0
            for c, (album, _visual) in enumerate(row):
                x = x0 + c * (BOOK_W + GAP)
                self._rects[album.id] = QRectF(x, row_top + TOP_PAD, BOOK_W, BOOK_H)
        total = TOP_MARGIN + len(rows) * ROW_H + BOTTOM_HINT
        changed = int(total) != int(self._total_height)
        self._total_height = total
        if changed:
            self.updateGeometry()

    def _lifted_rect(self, album_id: int) -> QRectF | None:
        rect = self._rects.get(album_id)
        if rect is None:
            return None
        lift = 0.0
        if album_id == self._hover_id:
            lift = HOVER_LIFT
        elif album_id == self._selected_id:
            lift = SELECT_LIFT
        return rect.translated(0, -lift)

    def _edit_rect_for(self, lifted: QRectF) -> QRectF:
        cx = lifted.right() - 17.0
        cy = lifted.top() + 17.0
        return QRectF(cx - 15.0, cy - 15.0, 30.0, 30.0)

    # ---------- 绘制 ----------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0, 0, w, h)
        # 墙面：暖奶油渐变 + 顶部柔光 + 细条纹壁纸
        wall = QLinearGradient(0, 0, 0, h)
        wall.setColorAt(0.0, QColor("#F7EFE2"))
        wall.setColorAt(0.55, QColor("#F1E6D5"))
        wall.setColorAt(1.0, QColor("#EADDC9"))
        p.fillRect(rect, wall)
        # 极淡的竖条壁纸
        stripe_w = 74.0
        for i in range(int(w / stripe_w) + 2):
            if i % 2 == 0:
                p.fillRect(QRectF(i * stripe_w - stripe_w / 2, 0, stripe_w / 2, h), QColor(190, 160, 120, 10))
        glow = QRadialGradient(QPointF(w * 0.5, -h * 0.08), max(w * 0.72, 360.0))
        glow.setColorAt(0.0, QColor(255, 246, 228, 150))
        glow.setColorAt(0.55, QColor(255, 240, 215, 42))
        glow.setColorAt(1.0, QColor(255, 240, 215, 0))
        p.fillRect(rect, glow)
        # 底部轻微暖影，让书架有“靠墙”的纵深
        foot = QLinearGradient(0, h * 0.72, 0, h)
        foot.setColorAt(0.0, QColor(120, 84, 50, 0))
        foot.setColorAt(1.0, QColor(120, 84, 50, 22))
        p.fillRect(rect, foot)

        if not self._items:
            self._paint_empty_shelves(p, w)
            return

        # 1. 逐排画书（先画未被选中的，最后画悬停的，保证悬停书本的阴影压在上层）
        order: list[Album] = []
        hover_item: Album | None = None
        for album, _visual in self._items:
            if album.id == self._hover_id:
                hover_item = album
            else:
                order.append(album)
        if hover_item is not None:
            order.append(hover_item)
        visuals = {album.id: visual for album, visual in self._items}
        for album in order:
            visual = visuals[album.id]
            lifted = self._lifted_rect(album.id)
            if lifted is None:
                continue
            # 悬停或选中时，书下方出现接触阴影
            if album.id in (self._hover_id, self._selected_id):
                cy = lifted.bottom() + 4.0
                contact = QRadialGradient(QPointF(lifted.center().x(), cy), lifted.width() * 0.68)
                contact.setColorAt(0.0, QColor(60, 38, 20, 72))
                contact.setColorAt(0.62, QColor(60, 38, 20, 26))
                contact.setColorAt(1.0, QColor(60, 38, 20, 0))
                p.save()
                p.translate(lifted.center().x(), cy)
                p.scale(1.0, 0.15)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(contact))
                p.drawEllipse(QPointF(0, 0), lifted.width() * 0.68, lifted.width() * 0.68)
                p.restore()
            paint_book_with_shadow(p, lifted, visual)
            if album.id == self._selected_id:
                # 选中的书：柿子红细框 + 顶部一条金色书签带
                halo = QPainterPath()
                halo.addRoundedRect(lifted.adjusted(-3.0, -3.0, 3.0, 3.0), 8.0, 8.0)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(theme.ACCENT), 2.0))
                p.drawPath(halo)
                self._paint_bookmark(p, lifted)

        # 2. 每排的实木搁板（最后画，略微压住书根，像真的搁在上面）
        for shelf_y in self._row_shelf_y:
            self._paint_shelf(p, shelf_y, w)

        # 3. 悬停书右上角的「编辑封面」小按钮
        self._edit_rect = None
        if hover_item is not None:
            lifted = self._lifted_rect(hover_item.id)
            if lifted is not None:
                er = self._edit_rect_for(lifted)
                self._edit_rect = er
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(40, 24, 12, 55))
                p.drawEllipse(er.center() + QPointF(0, 1.6), 15.5, 15.5)
                p.setPen(QPen(QColor("#E7DBC9"), 1.0))
                p.setBrush(QColor("#FFFDF9"))
                p.drawEllipse(er.center(), 14.5, 14.5)
                f = QFont("Segoe UI Symbol")
                f.setPixelSize(13)
                p.setFont(f)
                p.setPen(QColor(theme.ACCENT))
                p.drawText(er, Qt.AlignmentFlag.AlignCenter, "✎")

        # 4. 底部操作提示
        hint_font = QFont("Microsoft YaHei UI")
        hint_font.setPixelSize(11)
        p.setFont(hint_font)
        p.setPen(QColor("#9A8A76"))
        hint = "单击选中一本书 · 双击打开 · 将鼠标停在书上，点右上角的小按钮即可编辑封面 · 右键更多操作"
        p.drawText(QRectF(0, h - 30.0, w, 22.0), Qt.AlignmentFlag.AlignCenter, hint)
        p.end()

    def _paint_empty_shelves(self, p: QPainter, w: float) -> None:
        # 空书架背景上留一块搁板作装饰（真正的引导按钮在 EmptyShelfState 上）
        shelf_y = self._total_height - 58.0
        plank = QRectF(60.0, shelf_y, max(40.0, w - 120.0), SHELF_THICK)
        self._paint_plank_shape(p, plank)

    def _paint_bookmark(self, p: QPainter, rect: QRectF) -> None:
        """从书顶垂下的短书签带：金色缎带 + 三角缺口。"""
        x = rect.right() - 36.0
        y = rect.top() - 3.0
        w = 10.0
        h = 30.0
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x + w, y)
        path.lineTo(x + w, y + h)
        path.lineTo(x + w / 2, y + h - 5.0)
        path.lineTo(x, y + h)
        path.closeSubpath()
        grad = QLinearGradient(x, y, x + w, y + h)
        grad.setColorAt(0.0, QColor("#F0C36A"))
        grad.setColorAt(1.0, QColor("#D89524"))
        p.setPen(QPen(QColor(120, 78, 20, 80), 0.8))
        p.setBrush(QBrush(grad))
        p.drawPath(path)

    def _paint_shelf(self, p: QPainter, shelf_y: float, w: float) -> None:
        left = 18.0
        right = w - 18.0
        if right - left < 40:
            return
        plank = QRectF(left, shelf_y, right - left, SHELF_THICK)
        # 搁板投在墙面上的柔和阴影
        for extra, dy, alpha in ((7.0, 9.0, 10), (4.0, 6.0, 14), (2.0, 3.5, 18)):
            sh = QRectF(left + extra * 0.4, shelf_y + dy, right - left - extra * 0.8, SHELF_THICK + extra)
            path = QPainterPath()
            path.addRoundedRect(sh, 4.0, 4.0)
            p.fillPath(path, QColor(70, 44, 24, alpha))
        self._paint_plank_shape(p, plank)
        # 搁板下方墙面上的大块软影
        below = QRectF(left + 6.0, shelf_y + SHELF_THICK, right - left - 12.0, 24.0)
        grad = QLinearGradient(below.topLeft(), below.bottomLeft())
        grad.setColorAt(0.0, QColor(72, 45, 24, 30))
        grad.setColorAt(0.5, QColor(72, 45, 24, 10))
        grad.setColorAt(1.0, QColor(72, 45, 24, 0))
        p.fillRect(below, grad)

    def _paint_plank_shape(self, p: QPainter, plank: QRectF) -> None:
        path = QPainterPath()
        path.addRoundedRect(plank, 3.5, 3.5)
        p.fillPath(path, QBrush(_wood_gradient(plank)))
        p.save()
        p.setClipPath(path)
        # 木纹：几条很淡的波状线
        for idx, frac in enumerate((0.24, 0.46, 0.67, 0.84)):
            y = plank.y() + plank.height() * frac
            curve = QPainterPath()
            curve.moveTo(plank.left(), y)
            step = 86.0
            x = plank.left()
            up = idx % 2 == 0
            while x < plank.right() + step:
                curve.quadTo(x + step * 0.25, y + (-1.4 if up else 1.4), x + step * 0.5, y)
                curve.quadTo(x + step * 0.75, y + (1.4 if up else -1.4), x + step, y)
                x += step
                up = not up
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(90, 54, 27, 64), 0.9))
            p.drawPath(curve)
        # 上沿受光高光 + 下沿压暗
        p.fillRect(QRectF(plank.left(), plank.top(), plank.width(), 2.0), QColor(255, 244, 222, 105))
        p.fillRect(QRectF(plank.left(), plank.bottom() - 2.4, plank.width(), 2.4), QColor(60, 36, 18, 74))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(92, 58, 30, 95), 0.9))
        p.drawPath(path)

    # ---------- 命中与交互 ----------
    def _hit_book(self, pos: QPointF) -> Album | None:
        for album, _visual in reversed(self._items):
            rect = self._rects.get(album.id)
            if rect is None:
                continue
            # 计入悬停抬起的高度，方便点中刚抬起的书
            if rect.adjusted(-2.0, -HOVER_LIFT - 2.0, 2.0, 2.0).contains(pos):
                return album
        return None

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = self._hit_book(pos)
        hid = hit.id if hit is not None else None
        if hid != self._hover_id:
            self._hover_id = hid
            self.update()
        if hit is not None:
            lifted = self._lifted_rect(hit.id)
            if lifted is not None and self._edit_rect_for(lifted).contains(pos):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            visual = next((v for a, v in self._items if a.id == hit.id), None)
            tip = f"《{hit.name}》" + (f" · {visual.subtitle}" if visual is not None and visual.subtitle else "")
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            self.unsetCursor()
            QToolTip.hideText()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_id is not None:
            self._hover_id = None
            self.update()
        self.unsetCursor()
        QToolTip.hideText()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        hit = self._hit_book(pos)
        if hit is None:
            return
        self.selectionRequested.emit(hit.id)
        lifted = self._rects.get(hit.id)
        if lifted is not None:
            lifted = lifted.translated(0, -HOVER_LIFT)
            if self._edit_rect_for(lifted).contains(pos):
                self.editCoverRequested.emit(hit.id)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_book(event.position())
            if hit is not None:
                self.openRequested.emit(hit.id)

    def _on_context_menu(self, pos) -> None:
        hit = self._hit_book(QPointF(pos))
        if hit is None:
            return
        self.selectionRequested.emit(hit.id)
        menu = QMenu(self)
        act_open = menu.addAction("打开这本书")
        act_cover = menu.addAction("编辑封面…")
        menu.addSeparator()
        act_rename = menu.addAction("重命名…")
        act_delete = menu.addAction("删除这本书")
        chosen = menu.exec(self.mapToGlobal(pos))
        if chosen is act_open:
            self.openRequested.emit(hit.id)
        elif chosen is act_cover:
            self.editCoverRequested.emit(hit.id)
        elif chosen is act_rename:
            self.renameRequested.emit(hit.id)
        elif chosen is act_delete:
            self.deleteRequested.emit(hit.id)


class ShelfEmptyIllustration(QWidget):
    """空书架插画：三本等您填写的“幽灵书”立在一块木搁板上。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(320, 150)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        shelf_y = h - 32.0
        colors = [("#D9A882", 0.0), ("#C7B48A", 42.0), ("#9FB3AE", 88.0)]
        books = [(62.0, 102.0, colors[0][0]), (92.0, 116.0, colors[1][0]), (134.0, 96.0, colors[2][0])]
        for x, bh, col in books:
            r = QRectF(x, shelf_y - bh, 34.0, bh)
            path = QPainterPath()
            path.addRoundedRect(r, 4.0, 4.0)
            c = QColor(col)
            c.setAlpha(46)
            p.fillPath(path, c)
            p.setBrush(Qt.BrushStyle.NoBrush)
            pen = QPen(QColor(col), 1.5, Qt.PenStyle.DashLine)
            pen.setDashPattern([3.0, 3.0])
            p.setPen(pen)
            p.drawPath(path)
            # 书脊条
            p.setPen(Qt.PenStyle.NoPen)
            c2 = QColor(col)
            c2.setAlpha(105)
            p.setBrush(c2)
            p.drawRoundedRect(QRectF(r.left() + 3.0, r.top() + 4.0, 4.0, r.height() - 8.0), 1.5, 1.5)
        # 中间那本上的加号
        cx, cy = 109.0, shelf_y - 62.0
        p.setPen(QPen(QColor(theme.ACCENT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - 8, cy), QPointF(cx + 8, cy))
        p.drawLine(QPointF(cx, cy - 8), QPointF(cx, cy + 8))
        # 小木搁板
        plank = QRectF(28.0, shelf_y, 232.0, 11.0)
        path = QPainterPath()
        path.addRoundedRect(plank, 3.5, 3.5)
        p.fillPath(path, QBrush(_wood_gradient(plank)))
        p.fillRect(QRectF(plank.left(), plank.top(), plank.width(), 1.6), QColor(255, 244, 222, 100))
        p.setPen(QPen(QColor(92, 58, 30, 80), 0.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        # 搁板下软影
        for i, alpha in enumerate((18, 11, 5)):
            y = plank.bottom() + 1.0 + i * 2.4
            p.fillRect(QRectF(plank.left() + 4 + i * 3, y, plank.width() - 8 - i * 6, 2.4), QColor(85, 55, 30, alpha))
        p.end()


class EmptyShelfState(QWidget):
    newRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(0)
        lay.setContentsMargins(32, 24, 32, 60)
        self.illus = ShelfEmptyIllustration(self)
        lay.addWidget(self.illus, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(12)
        self.title = QLabel("书架还空着，等你来写第一本书")
        self.title.setObjectName("emptyTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(12)
        self.desc = QLabel(
            "每一本书，都是你亲手划出的一个分类。\n"
            "新建一本书、为它挑一张喜欢的封面，再把想放在一起的照片一册一册收进去。"
        )
        self.desc.setObjectName("emptyDesc")
        self.desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc.setFixedWidth(560)
        lay.addWidget(self.desc, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(22)
        self.button = QPushButton("＋  新建第一本书")
        self.button.setObjectName("primaryButton")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setMinimumWidth(180)
        self.button.clicked.connect(self.newRequested.emit)
        lay.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(14)
        self.hint = QLabel("不会自动分类 · 分法、书名和封面全由你决定")
        self.hint.setObjectName("emptyHint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignHCenter)


class BookshelfView(QWidget):
    selectionChanged = Signal(int)        # 选中的书 id；没有书时 -1
    openBookRequested = Signal(int)
    editCoverRequested = Signal(int)
    renameBookRequested = Signal(int)
    deleteBookRequested = Signal(int)
    newBookRequested = Signal()

    def __init__(self, library: Library, thumbs: ImageProvider, parent: QWidget | None = None):
        super().__init__(parent)
        self.lib = library
        self.thumbs = thumbs
        self._albums: list[Album] = []
        self._resolved: list[ResolvedCover] = []
        self._selected_id: int | None = None
        self._custom_cache: dict[str, QPixmap | None] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.stack = QStackedWidget()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.canvas = ShelfCanvas()
        self.scroll.setWidget(self.canvas)
        self.empty = EmptyShelfState()
        self.stack.addWidget(self.scroll)
        self.stack.addWidget(self.empty)
        layout.addWidget(self.stack)
        self.canvas.selectionRequested.connect(self._on_selection_requested)
        self.canvas.openRequested.connect(self.openBookRequested.emit)
        self.canvas.editCoverRequested.connect(self.editCoverRequested.emit)
        self.canvas.renameRequested.connect(self.renameBookRequested.emit)
        self.canvas.deleteRequested.connect(self.deleteBookRequested.emit)
        self.empty.newRequested.connect(self.newBookRequested.emit)
        self.thumbs.ready.connect(self._on_thumb_ready)

    # ---------- 数据 ----------
    def selected_id(self) -> int | None:
        return self._selected_id

    def selected_album(self) -> Album | None:
        return next((a for a in self._albums if a.id == self._selected_id), None)

    def set_books(self, albums: list[Album], select_id: int | None = None) -> None:
        self._albums = list(albums)
        ids = [a.id for a in self._albums]
        if select_id is not None and select_id in ids:
            self._selected_id = select_id
        elif self._selected_id not in ids:
            self._selected_id = ids[0] if ids else None
        elif self._selected_id is None and ids:
            self._selected_id = ids[0]
        if not self._albums:
            self._resolved = []
            self.canvas.set_items([], None)
            self.stack.setCurrentIndex(1)
            self.selectionChanged.emit(-1)
            return
        self.stack.setCurrentIndex(0)
        self._resolve_all()
        self._rebuild_visuals()
        self.selectionChanged.emit(int(self._selected_id))

    def _resolve_all(self) -> None:
        self._resolved = []
        for album in self._albums:
            fresh = self.lib.collections_repo.get_album(album.id) or album
            info = resolve_book_cover(self.lib, fresh)
            self._resolved.append(info)
            if info.effective_mode in ("auto", "photo") and info.photo is not None:
                self.thumbs.request(info.photo)

    def _custom_pixmap(self, path: str) -> QPixmap | None:
        if path not in self._custom_cache:
            pm = QPixmap(path)
            self._custom_cache[path] = None if pm.isNull() else pm
        return self._custom_cache[path]

    def _rebuild_visuals(self) -> None:
        scroll_val = self.scroll.verticalScrollBar().value()
        items: list[tuple[Album, BookCoverVisual]] = []
        for info in self._resolved:
            image = None
            if info.effective_mode in ("auto", "photo") and info.photo is not None:
                image = self.thumbs.cached(info.photo.thumb_key)
            elif info.effective_mode == "custom" and info.custom_path:
                image = self._custom_pixmap(info.custom_path)
            visual = info.visual(image)
            items.append((info.album, visual))
        self.canvas.set_items(items, self._selected_id)
        self.scroll.verticalScrollBar().setValue(scroll_val)

    def _on_thumb_ready(self, key: str) -> None:
        if not self.isVisible():
            return
        if any(info.photo is not None and info.photo.thumb_key == key for info in self._resolved):
            self._rebuild_visuals()

    def _on_selection_requested(self, album_id: int) -> None:
        if album_id != self._selected_id:
            self._selected_id = album_id
            self.canvas.set_selected(album_id)
            self.selectionChanged.emit(album_id)

    def clear_custom_cache(self) -> None:
        self._custom_cache.clear()
