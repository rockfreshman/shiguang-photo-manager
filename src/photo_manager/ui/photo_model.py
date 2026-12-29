"""缩略图网格的 Qt 模型与卡片绘制委托 —— 暖纸画廊风格的「相纸卡片」。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ..domain import rules
from ..domain.models import Photo
from . import theme

if TYPE_CHECKING:  # pragma: no cover
    from .grid_view import PhotoGrid


class PhotoListModel(QAbstractListModel):
    PhotoRole = Qt.ItemDataRole.UserRole + 1

    def __init__(self, parent: Any = None):
        super().__init__(parent)
        self._photos: list[Photo] = []
        self._index_by_id: dict[int, int] = {}

    def reset_photos(self, photos: list[Photo]) -> None:
        self.beginResetModel()
        self._photos = list(photos)
        self._index_by_id = {p.id: i for i, p in enumerate(self._photos)}
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._photos)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._photos)):
            return None
        photo = self._photos[index.row()]
        if role == self.PhotoRole:
            return photo
        if role == Qt.ItemDataRole.DisplayRole:
            return photo.filename
        if role == Qt.ItemDataRole.ToolTipRole:
            return photo.path
        return None

    def photo(self, row: int) -> Photo | None:
        if 0 <= row < len(self._photos):
            return self._photos[row]
        return None

    def row_of(self, photo_id: int) -> int:
        return self._index_by_id.get(photo_id, -1)

    def photos(self) -> list[Photo]:
        return list(self._photos)


class PhotoCardDelegate(QStyledItemDelegate):
    """在暖纸背景上绘制一张张「装裱好的相纸」：白卡、软阴影、柿子红选中描边。"""

    RADIUS = 16
    INFO_H = 54
    CARD_BG = "#FFFDF9"
    CARD_BG_HOVER = "#FFFEFB"
    CARD_BG_SELECTED = "#FFFBF5"
    CARD_BORDER = "#EBE0D0"
    CARD_BORDER_HOVER = "#DFCEB8"
    MATTE = "#F2EBDF"        # 相纸内衬（缩略图底色）
    MATTE_MISSING = "#F4EEE6"

    def __init__(self, grid: "PhotoGrid"):
        super().__init__(grid)
        self.grid = grid

    def _draw_soft_shadow(self, painter: QPainter, card: QRect, selected: bool) -> None:
        """用几层低透明度的暖棕色圆角形状模拟柔和投影。"""
        r, g, b = theme.SHADOW_RGB
        layers = ((5.2, 5.0, 9), (3.2, 3.4, 11), (1.6, 2.0, 14))
        for grow, dy, alpha in layers:
            rect = QRectF(card).adjusted(-grow * 0.6, -grow * 0.25 + dy, grow * 0.6, grow * 0.6 + dy)
            path = QPainterPath()
            path.addRoundedRect(rect, self.RADIUS + grow * 0.7, self.RADIUS + grow * 0.7)
            color = QColor(r, g, b)
            color.setAlpha(alpha + (8 if selected else 0))
            painter.fillPath(path, color)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        photo: Photo | None = index.data(PhotoListModel.PhotoRole)
        if photo is None or not isinstance(photo, Photo):
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = option.rect
        m = 8
        card = QRect(rect.x() + m, rect.y() + 6, rect.width() - 2 * m, rect.height() - 18)
        if card.width() < 50 or card.height() < 90:
            painter.restore()
            return

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = self.grid.hover_row == index.row()
        self._draw_soft_shadow(painter, card, selected)

        card_path = QPainterPath()
        card_path.addRoundedRect(QRectF(card), self.RADIUS, self.RADIUS)
        if selected:
            bg, border, pen_w = QColor(self.CARD_BG_SELECTED), QColor(theme.ACCENT), 2.0
        elif hovered:
            bg, border, pen_w = QColor(self.CARD_BG_HOVER), QColor(self.CARD_BORDER_HOVER), 1.0
        else:
            bg, border, pen_w = QColor(self.CARD_BG), QColor(self.CARD_BORDER), 1.0
        painter.setBrush(bg)
        painter.setPen(QPen(border, pen_w))
        painter.drawPath(card_path)

        # ---------- 相纸内衬与照片 ----------
        ix = card.x() + 8
        iy = card.y() + 8
        iw = max(10, card.width() - 16)
        ih = max(10, card.height() - self.INFO_H - 8)
        img_rect = QRect(ix, iy, iw, ih)
        img_path = QPainterPath()
        img_path.addRoundedRect(QRectF(img_rect), 11, 11)
        painter.save()
        painter.setClipPath(img_path)
        painter.fillRect(img_rect, QColor(self.MATTE_MISSING if photo.missing else self.MATTE))

        pixmap = None
        if not photo.missing:
            pixmap = self.grid.provider.request(photo)
        if pixmap is not None and not pixmap.isNull():
            scaled = pixmap.scaled(
                img_rect.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            px = img_rect.x() + (img_rect.width() - scaled.width()) // 2
            py = img_rect.y() + (img_rect.height() - scaled.height()) // 2
            painter.drawPixmap(px, py, scaled)
        else:
            # 占位：用大号衬线体格式名做水印，底部给出一行状态
            badge = rules.badge_text(photo.ext)
            big = QFont("Georgia")
            big.setFamilies(["Georgia", "Microsoft YaHei UI"])
            big.setPixelSize(25)
            big.setWeight(QFont.Weight.Bold)
            painter.setFont(big)
            painter.setPen(QColor("#D8C5AE") if not photo.missing else QColor("#DDBEB2"))
            painter.drawText(img_rect.adjusted(0, -14, 0, -14), Qt.AlignmentFlag.AlignCenter, badge)
            small = QFont("Microsoft YaHei UI")
            small.setPixelSize(11)
            painter.setFont(small)
            if photo.missing:
                status, color = "文件缺失", QColor("#B5675A")
            elif self.grid.provider.failed(photo.thumb_key):
                status, color = "无法预览", QColor("#A47E51")
            else:
                status, color = "载入中…", QColor("#A99984")
            painter.setPen(color)
            painter.drawText(img_rect.adjusted(0, 26, 0, 0), Qt.AlignmentFlag.AlignCenter, status)
        painter.restore()

        # ---------- 左上角格式小胶囊 ----------
        badge = rules.badge_text(photo.ext)
        badge_font = QFont("Segoe UI")
        badge_font.setPixelSize(9)
        badge_font.setBold(True)
        painter.setFont(badge_font)
        fm = QFontMetrics(badge_font)
        bw = fm.horizontalAdvance(badge) + 14
        bh = 18
        badge_rect = QRectF(img_rect.x() + 7, img_rect.y() + 7, bw, bh)
        kind = rules.format_kind(photo.ext)
        if kind == "raw":
            pill_bg, pill_fg = QColor(theme.ACCENT), QColor("#FFF9F2")
        elif kind == "jpeg":
            pill_bg, pill_fg = QColor("#5C6E79"), QColor("#FFFDF8")
        else:
            pill_bg, pill_fg = QColor("#897A68"), QColor("#FFFDF8")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pill_bg)
        painter.drawRoundedRect(badge_rect, 5.5, 5.5)
        painter.setPen(pill_fg)
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge)

        # ---------- 右上角：选中勾选 ----------
        if selected:
            cx = img_rect.right() - 17
            cy = img_rect.top() + 17
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(QPointF(cx, cy), 11.5, 11.5)
            painter.setPen(QPen(QColor("#FFF9F2"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline([QPointF(cx - 5.2, cy + 0.2), QPointF(cx - 1.4, cy + 4.0), QPointF(cx + 5.4, cy - 3.4)])

        # ---------- 右下角：收藏星标 ----------
        if photo.favorite:
            cx = img_rect.right() - 17
            cy = img_rect.bottom() - 17
            painter.setPen(QPen(QColor("#EBD9BF"), 1.0))
            painter.setBrush(QColor(255, 251, 243, 242))
            painter.drawEllipse(QPointF(cx, cy), 10.5, 10.5)
            star_font = QFont("Segoe UI Symbol")
            star_font.setPixelSize(12)
            painter.setFont(star_font)
            painter.setPen(QColor(theme.STAR))
            painter.drawText(QRectF(cx - 11, cy - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, "★")

        # ---------- 信息区：文件名 + 日期 / 星级 ----------
        info_top = img_rect.bottom() + 3
        info_x = card.x() + 11
        info_w = max(20, card.width() - 22)
        title_font = QFont("Microsoft YaHei UI")
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        fm_title = QFontMetrics(title_font)
        shown_name = fm_title.elidedText(photo.filename, Qt.TextElideMode.ElideMiddle, info_w)
        painter.setPen(QColor("#A99B8A" if photo.missing else theme.TEXT))
        painter.drawText(
            QRect(info_x, info_top + 3, info_w, 19),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            shown_name,
        )
        meta_font = QFont("Georgia")
        meta_font.setFamilies(["Georgia", "Microsoft YaHei UI"])
        meta_font.setPixelSize(11)
        painter.setFont(meta_font)
        if photo.missing:
            date_text, date_color = "文件缺失", QColor("#B5675A")
        else:
            date_text, date_color = rules.format_taken_short(photo.taken_at), QColor("#968673")
        painter.setPen(date_color)
        painter.drawText(
            QRect(info_x, info_top + 25, info_w, 17),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            date_text,
        )
        if photo.rating > 0 and not photo.missing:
            star_font = QFont("Segoe UI Symbol")
            star_font.setPixelSize(11)
            painter.setFont(star_font)
            painter.setPen(QColor(theme.STAR))
            painter.drawText(
                QRect(info_x, info_top + 25, info_w, 17),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                "★" * photo.rating,
            )
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        size = option.rect.size()
        if size.width() > 0 and size.height() > 0:
            return size
        return QSize(198, 216)
