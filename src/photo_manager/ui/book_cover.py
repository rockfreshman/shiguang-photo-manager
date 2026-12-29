"""书籍封面渲染与解析 —— 让每一本书都像书架上真实立着的精装书。

- 封面完全由用户控制：自动取书内第一张照片 / 指定书内照片 / 上传自定义图片；
  另外可拖动取景、缩放、选择书脊布料颜色。
- 渲染函数同时用于书架、右侧详情封面预览与「编辑封面」对话框，保证所见即所得。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.imaging import load_standard_image
from ..domain.models import Album, Photo
from ..services.library import Library
from . import theme

BOOK_ASPECT = 1.40  # 书高 / 书宽

# 书脊布料色与 infra.repositories.BOOK_SPINE_PALETTE 保持一致
SPINE_COLORS: list[tuple[str, str]] = [
    ("#B9522E", "柿子红"), ("#D39A3C", "琥珀黄"), ("#3F7D8C", "湖蓝"),
    ("#4D7C5B", "苔绿"), ("#7D5E8C", "茄紫"), ("#B06678", "豆沙"),
    ("#8A6A4F", "焦糖棕"), ("#364B63", "墨蓝"), ("#6E7C54", "橄榄"),
    ("#A65D45", "砖陶"), ("#54555E", "墨灰"), ("#C2A87C", "亚麻"),
]
_DEFAULT_SPINE = "#B9522E"


# ---------------------------------------------------------------------------
# 数据解析（只读：从数据库/磁盘解析出实际应显示的封面，不自动分配任何分类）
# ---------------------------------------------------------------------------
@dataclass
class ResolvedCover:
    album: Album
    title: str
    count: int
    effective_mode: str           # auto | photo | custom
    fallback: bool                # 设定不可用，已回退到自动
    photo: Photo | None           # custom 时无
    custom_path: str | None
    focus_x: float
    focus_y: float
    zoom: float
    spine_color: str

    def description(self) -> str:
        if self.effective_mode == "custom":
            return "自定义图片"
        if self.effective_mode == "photo":
            return "书中照片"
        if self.photo is not None:
            text = "自动 · 书内第一张照片"
        else:
            text = "默认布面（书内还没有照片）"
        if self.fallback:
            text += " · 原设定封面已不可用"
        return text

    def subtitle(self) -> str:
        return f"{self.count} 张照片" if self.count else "空书 · 待收录"

    def visual(self, image: QPixmap | None = None) -> "BookCoverVisual":
        return BookCoverVisual(
            title=self.title,
            spine_color=self.spine_color,
            subtitle=self.subtitle(),
            image=image,
            focus_x=self.focus_x,
            focus_y=self.focus_y,
            zoom=self.zoom,
        )


def resolve_book_cover(library: Library, album: Album, photos: list[Photo] | None = None) -> ResolvedCover:
    """按用户设定解析封面。不会有任何自动分类；'auto' 仅表示取书内第一张照片。"""
    repo = library.collections_repo
    if photos is None:
        photos = repo.list_album_photos(album.id)
    first = photos[0] if photos else None
    requested = album.cover_mode or "auto"
    effective = "auto"
    fallback = False
    photo: Photo | None = None
    custom_path: str | None = None

    if requested == "custom":
        if album.cover_image_path and os.path.isfile(album.cover_image_path):
            effective = "custom"
            custom_path = album.cover_image_path
        else:
            fallback = True
    elif requested == "photo":
        candidate = library.photos.get(album.cover_photo_id) if album.cover_photo_id else None
        if (
            candidate is not None
            and not candidate.missing
            and any(p.id == candidate.id for p in photos)
        ):
            effective = "photo"
            photo = candidate
        else:
            fallback = True

    if effective == "auto":
        photo = first
    fx, fy, zm = album.cover_focus_x, album.cover_focus_y, album.cover_zoom
    if fallback:
        fx, fy, zm = 0.5, 0.5, 1.0
    spine = album.spine_color if (album.spine_color and len(album.spine_color) == 7) else _DEFAULT_SPINE
    return ResolvedCover(
        album=album,
        title=album.name,
        count=len(photos),
        effective_mode=effective,
        fallback=fallback,
        photo=photo,
        custom_path=custom_path,
        focus_x=max(0.0, min(1.0, float(fx))),
        focus_y=max(0.0, min(1.0, float(fy))),
        zoom=max(1.0, min(3.0, float(zm))),
        spine_color=spine,
    )


def pil_to_qpixmap(img) -> QPixmap:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


def pixmap_from_image_file(path: str, max_side: int = 1600) -> QPixmap | None:
    """把用户选择的任意受支持图片安全解码为 QPixmap（用于编辑封面的实时预览）。"""
    try:
        img = load_standard_image(path, max_side=max_side)
        if max(img.size) > max_side:
            from PIL import Image
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return pil_to_qpixmap(img)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 视觉描述
# ---------------------------------------------------------------------------
@dataclass
class BookCoverVisual:
    title: str
    spine_color: str = _DEFAULT_SPINE
    subtitle: str = ""
    image: QPixmap | None = None
    focus_x: float = 0.5
    focus_y: float = 0.5
    zoom: float = 1.0

    @property
    def has_image(self) -> bool:
        return self.image is not None and not self.image.isNull()


# ---------------------------------------------------------------------------
# 纯绘制：书脊 + 布面 / 图片封面 + 书名与册数
# ---------------------------------------------------------------------------
def _valid_color(color: str) -> QColor:
    c = QColor(color)
    if not c.isValid():
        c = QColor(_DEFAULT_SPINE)
    return c


def _wrap_lines(text: str, max_width: float, font: QFont, max_lines: int) -> list[str]:
    fm = QFontMetrics(font)
    lines: list[str] = []
    cur = ""
    for ch in (text or ""):
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if not cur or fm.horizontalAdvance(cur + ch) <= max_width:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur or not lines:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and fm.horizontalAdvance(last + "…") > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    # 避免最后一行只剩孤零零一个字（如“暮色与晚 / 霞”），从上一行挪一个字下来
    if len(lines) > 1 and len(lines[-1]) == 1 and len(lines[-2]) > 2:
        lines[-1] = lines[-2][-1] + lines[-1]
        lines[-2] = lines[-2][:-1]
    return lines or [""]


def _draw_centered_lines(
    painter: QPainter, lines: list[str], font: QFont, color: QColor, cx: float,
    top: float, line_height: float, shadow: bool = False,
) -> float:
    """居中绘制多行文字，返回文字块底部 y。"""
    painter.setFont(font)
    fm = QFontMetrics(font)
    y = top
    for line in lines:
        rect = QRectF(cx - 500, y, 1000, line_height)
        if shadow:
            painter.setPen(QColor(24, 14, 8, 130))
            painter.drawText(rect.translated(0, max(1.0, line_height * 0.045)), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, line)
        painter.setPen(color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, line)
        y += fm.height() if line_height <= 0 else line_height
    return y


def _paint_cloth(painter: QPainter, body: QRectF, visual: BookCoverVisual) -> None:
    spine = _valid_color(visual.spine_color)
    # 布面渐变：左上受光，右下略深
    grad = QLinearGradient(body.topLeft(), body.bottomRight())
    grad.setColorAt(0.0, spine.lighter(122))
    grad.setColorAt(0.45, spine.lighter(104))
    grad.setColorAt(1.0, spine.darker(126))
    painter.fillRect(body, grad)
    # 柔和高光
    glow = QRadialGradient(QPointF(body.x() + body.width() * 0.26, body.y() + body.height() * 0.16), body.width() * 0.85)
    glow.setColorAt(0.0, QColor(255, 246, 230, 58))
    glow.setColorAt(0.55, QColor(255, 246, 230, 16))
    glow.setColorAt(1.0, QColor(255, 246, 230, 0))
    painter.fillRect(body, glow)

    unit = body.width() / 128.0
    inset = max(5.0, 8.0 * unit)
    frame = QRectF(body.x() + inset, body.y() + inset, body.width() - 2 * inset, body.height() - 2 * inset)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 243, 222, 96), max(1.0, 1.15 * unit)))
    painter.drawRoundedRect(frame, 3.0 * unit, 3.0 * unit)
    inner = frame.adjusted(3.4 * unit, 3.4 * unit, -3.4 * unit, -3.4 * unit)
    painter.setPen(QPen(QColor(255, 243, 222, 46), max(0.8, 0.8 * unit)))
    painter.drawRoundedRect(inner, 2.4 * unit, 2.4 * unit)

    cx = body.center().x()
    # 布面封面上的书徽：双层圆环 + 中心小日点（与拾光镜头标一脉相承）
    # 封面不印任何文字：书徽居中，下面只留烫金几何纹样
    emblem_y = body.y() + body.height() * 0.385
    r = max(7.0, body.width() * 0.105)
    painter.setPen(QPen(QColor(255, 243, 222, 175), max(1.1, 1.3 * unit)))
    painter.setBrush(QColor(255, 243, 222, 22))
    painter.drawEllipse(QPointF(cx, emblem_y), r, r)
    painter.setPen(QPen(QColor(255, 243, 222, 120), max(0.8, 0.9 * unit)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(cx, emblem_y), r * 0.62, r * 0.62)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 243, 222, 205))
    painter.drawEllipse(QPointF(cx, emblem_y), r * 0.20, r * 0.20)
    # 徽章两侧的细线
    painter.setPen(QPen(QColor(255, 243, 222, 95), max(0.8, 0.85 * unit)))
    for sign in (-1, 1):
        x1 = cx + sign * (r + 7 * unit)
        x2 = cx + sign * (r + 25 * unit)
        painter.drawLine(QPointF(x1, emblem_y), QPointF(x2, emblem_y))

    # 下部烫金纹样：短横线 + 小菱形 + 三颗小星点，代替封面文字
    y = body.y() + body.height() * 0.635
    painter.setPen(QPen(QColor(255, 243, 222, 112), max(0.8, 0.85 * unit)))
    half = body.width() * 0.17
    painter.drawLine(QPointF(cx - half, y), QPointF(cx - 7 * unit, y))
    painter.drawLine(QPointF(cx + 7 * unit, y), QPointF(cx + half, y))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 243, 222, 190))
    d = 2.3 * unit
    painter.drawPolygon([QPointF(cx, y - d), QPointF(cx + d, y), QPointF(cx, y + d), QPointF(cx - d, y)])
    # 三颗由小到大的烫金小点
    for ox, rr, alpha in ((-11.0, 1.6, 135), (0.0, 2.2, 185), (11.0, 1.6, 135)):
        painter.setBrush(QColor(255, 243, 222, alpha))
        painter.drawEllipse(QPointF(cx + ox * unit, y + 17 * unit), rr * unit, rr * unit)


def _paint_image_cover(painter: QPainter, body: QRectF, visual: BookCoverVisual) -> None:
    pm = visual.image
    assert pm is not None
    pw, ph = max(1, pm.width()), max(1, pm.height())
    target_ratio = body.width() / max(1.0, body.height())
    if pw / ph > target_ratio:
        base_w, base_h = ph * target_ratio, float(ph)
    else:
        base_w, base_h = float(pw), pw / target_ratio
    z = max(1.0, min(3.0, visual.zoom))
    crop_w, crop_h = base_w / z, base_h / z
    sx = max(0.0, min(pw - crop_w, visual.focus_x * (pw - crop_w)))
    sy = max(0.0, min(ph - crop_h, visual.focus_y * (ph - crop_h)))
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(body, pm, QRectF(sx, sy, crop_w, crop_h))

    # 顶部微光，让照片有印刷品的光泽
    top_light = QLinearGradient(body.topLeft(), body.topLeft() + QPointF(0, body.height() * 0.30))
    top_light.setColorAt(0.0, QColor(255, 248, 235, 46))
    top_light.setColorAt(1.0, QColor(255, 248, 235, 0))
    painter.fillRect(body, top_light)

    # 封面不再印书名/张数等任何文字：保留照片本体与顶部微光


def _paint_spine(painter: QPainter, rect: QRectF, spine_w: float, spine_color: str) -> None:
    base = _valid_color(spine_color)
    x = rect.x()
    grad = QLinearGradient(x, 0, x + spine_w, 0)
    grad.setColorAt(0.0, base.darker(140))
    grad.setColorAt(0.22, base.darker(112))
    grad.setColorAt(0.45, base.lighter(116))
    grad.setColorAt(0.72, base)
    grad.setColorAt(1.0, base.darker(140))
    painter.fillRect(QRectF(x, rect.y(), spine_w, rect.height()), grad)
    # 书脊上下烫金小横饰
    unit = rect.width() / 140.0
    gold = QColor(246, 226, 190, 190)
    for fy in (0.065, 0.088, 0.915, 0.938):
        y = rect.y() + rect.height() * fy
        painter.setPen(QPen(gold, max(1.0, 1.2 * unit)))
        painter.drawLine(QPointF(x + spine_w * 0.18, y), QPointF(x + spine_w * 0.82, y))
    # 书脊上的一小点烫金圆点
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(246, 226, 190, 170))
    painter.drawEllipse(QPointF(x + spine_w * 0.5, rect.y() + rect.height() * 0.135), max(1.2, 1.5 * unit), max(1.2, 1.5 * unit))


def paint_book_cover(painter: QPainter, rect: QRectF, visual: BookCoverVisual, *, radius: float = 6.0) -> None:
    """在 rect 内绘制一本立着的书（书脊在左，正面封面朝前）。"""
    rect = QRectF(rect)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    book_path = QPainterPath()
    book_path.addRoundedRect(rect, radius, radius)
    spine_w = max(7.0, rect.width() * 0.094)
    body = QRectF(rect.x() + spine_w, rect.y(), rect.width() - spine_w, rect.height())

    painter.save()
    painter.setClipPath(book_path)
    if visual.has_image:
        _paint_image_cover(painter, body, visual)  # 图片铺满正面，书脊稍后覆盖
    else:
        _paint_cloth(painter, body, visual)
    # 左侧书脊覆盖在图片/布面之上
    _paint_spine(painter, rect, spine_w, visual.spine_color)
    # 书脊与正面之间的压槽线
    painter.setPen(QPen(QColor(20, 12, 6, 82), max(0.9, rect.width() / 140.0)))
    painter.drawLine(QPointF(body.x(), rect.y()), QPointF(body.x(), rect.y() + rect.height()))
    painter.setPen(QPen(QColor(255, 250, 240, 52), max(0.7, rect.width() / 190.0)))
    painter.drawLine(QPointF(body.x() + max(1.0, rect.width() / 140.0), rect.y()), QPointF(body.x() + max(1.0, rect.width() / 140.0), rect.y() + rect.height()))
    # 右侧纸页边缘的柔光
    edge = QLinearGradient(rect.right() - rect.width() * 0.035, 0, rect.right(), 0)
    edge.setColorAt(0.0, QColor(255, 250, 240, 0))
    edge.setColorAt(1.0, QColor(255, 250, 240, 62))
    painter.fillRect(QRectF(rect.right() - rect.width() * 0.035, rect.y(), rect.width() * 0.035, rect.height()), edge)
    painter.restore()

    # 外轮廓描边，让浅色封面也能从墙面/阴影中分离出来
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(55, 36, 20, 72), max(0.8, rect.width() / 150.0)))
    painter.drawPath(book_path)
    painter.restore()


def paint_book_with_shadow(painter: QPainter, rect: QRectF, visual: BookCoverVisual, *, radius: float | None = None) -> None:
    """在任意背景上绘制带柔和落地投影的一本书（rect 为整本书的区域）。"""
    r = max(4.0, rect.width() * 0.042) if radius is None else radius
    rgb = theme.SHADOW_RGB
    # 多层扩散 + 向下偏移的暖棕投影，模拟书立在台面上的体积感
    for grow, dy, alpha in ((rect.width() * 0.060, rect.height() * 0.034, 14), (rect.width() * 0.040, rect.height() * 0.024, 18), (rect.width() * 0.020, rect.height() * 0.014, 24)):
        sh = QRectF(rect).adjusted(-grow, -grow * 0.35 + dy, grow, grow * 0.75 + dy)
        path = QPainterPath()
        path.addRoundedRect(sh, r + grow * 0.7, r + grow * 0.7)
        c = QColor(*rgb)
        c.setAlpha(alpha)
        painter.fillPath(path, c)
    paint_book_cover(painter, rect, visual, radius=r)


# ---------------------------------------------------------------------------
# 预览控件（详情面板 / 编辑封面对话框共用）
# ---------------------------------------------------------------------------
class BookCoverPreview(QWidget):
    """把一本书画在暖沙色衬底上；interactive=True 时支持在封面上拖动取景。"""

    focusChanged = Signal(float, float)

    def __init__(self, parent: QWidget | None = None, interactive: bool = False, height: int = 304):
        super().__init__(parent)
        self.interactive = interactive
        self._visual = BookCoverVisual(title="")
        self._dragging = False
        self._drag_pos = QPointF()
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip("在封面上按住拖动可调整取景" if interactive else "")
        if interactive:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_visual(self, visual: BookCoverVisual) -> None:
        self._visual = visual
        self.update()

    def visual(self) -> BookCoverVisual:
        return self._visual

    def reset_framing(self) -> None:
        self._visual.focus_x = 0.5
        self._visual.focus_y = 0.5
        self._visual.zoom = 1.0
        self.update()
        self.focusChanged.emit(self._visual.focus_x, self._visual.focus_y)

    def book_rect(self) -> QRectF:
        w, h = float(self.width()), float(self.height())
        margin_x = max(18.0, w * 0.085)
        avail_h = max(20.0, h - 30.0)
        avail_w = max(20.0, w - 2 * margin_x)
        book_h = min(avail_h, avail_w * BOOK_ASPECT)
        book_w = book_h / BOOK_ASPECT
        return QRectF((w - book_w) / 2.0, (h - book_h) / 2.0 - 1.0, book_w, book_h)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor("#F3ECE1"))
        grad.setColorAt(1.0, QColor("#E9DFD0"))
        p.fillPath(path, grad)
        # 衬底上的柔和暖光
        glow = QRadialGradient(QPointF(rect.center().x(), rect.y() + rect.height() * 0.12), rect.width() * 0.75)
        glow.setColorAt(0.0, QColor(255, 248, 234, 110))
        glow.setColorAt(1.0, QColor(255, 248, 234, 0))
        p.fillPath(path, glow)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#E2D6C4"), 1.0))
        p.drawPath(path)
        book = self.book_rect()
        # 书本落在衬底上的接触阴影
        base_y = book.bottom() + book.height() * 0.025
        contact = QRadialGradient(QPointF(book.center().x(), base_y), book.width() * 0.62)
        contact.setColorAt(0.0, QColor(60, 40, 22, 70))
        contact.setColorAt(0.65, QColor(60, 40, 22, 24))
        contact.setColorAt(1.0, QColor(60, 40, 22, 0))
        p.save()
        p.translate(book.center().x(), base_y)
        p.scale(1.0, 0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(contact))
        p.drawEllipse(QPointF(0, 0), book.width() * 0.62, book.width() * 0.62)
        p.restore()
        paint_book_with_shadow(p, book, self._visual)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.interactive and self._visual.has_image and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not (self.interactive and self._dragging):
            return
        pos = event.position()
        dx = pos.x() - self._drag_pos.x()
        dy = pos.y() - self._drag_pos.y()
        self._drag_pos = pos
        self._visual.focus_x = max(0.0, min(1.0, self._visual.focus_x - dx / max(40.0, self.width() * 0.72)))
        self._visual.focus_y = max(0.0, min(1.0, self._visual.focus_y - dy / max(40.0, self.height() * 0.72)))
        self.update()
        self.focusChanged.emit(self._visual.focus_x, self._visual.focus_y)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.interactive else Qt.CursorShape.ArrowCursor)
