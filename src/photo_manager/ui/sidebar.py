"""左侧导航栏：照片库、我的书架、书籍列表、时间轴、标签。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
)

from ..domain.models import Album, Tag
from . import theme

ROLE_SPEC = Qt.ItemDataRole.UserRole
ROLE_KEY = Qt.ItemDataRole.UserRole + 1


def spec_key(spec: dict[str, Any]) -> str:
    view = spec.get("view", "all")
    if view == "timeline":
        month = spec.get("month")
        return f"timeline:{spec.get('year')}:{'' if month is None else int(month)}"
    if view == "album":
        return f"album:{spec.get('album_id')}"
    if view == "tag":
        return f"tag:{spec.get('tag_id')}"
    return view


class SidebarDelegate(QStyledItemDelegate):
    """整行圆角高亮的侧栏自绘：左列名称 + 右侧数量，避免两列各自成块。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        view = self.parent()
        if view is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        vw = view.viewport().width()
        y = option.rect.y()
        h = option.rect.height()
        if index.column() != 0:
            painter.restore()
            return
        # 清空整行底色，避免旧像素残留（树视图不会为每个单元格自动擦除背景）
        painter.fillRect(QRect(0, y, vw, h), QColor(theme.BG1))
        spec = index.data(ROLE_SPEC)
        if not isinstance(spec, dict):
            # 分组标题
            font = QFont("Microsoft YaHei UI")
            font.setPixelSize(11)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor("#9C8E7D"))
            painter.drawText(QRect(20, y, max(20, vw - 30), h),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
            painter.restore()
            return
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hovered:
            path = QPainterPath()
            path.addRoundedRect(QRectF(4, y + 1, vw - 8, h - 2), 8, 8)
            painter.fillPath(path, QColor(theme.ACCENT_SOFT if selected else theme.BG3))
        if selected:
            bar = QPainterPath()
            bar.addRoundedRect(QRectF(11, y + h / 2 - 8, 3, 16), 1.5, 1.5)
            painter.fillPath(bar, QColor(theme.ACCENT))

        depth = 0
        parent = index.parent()
        while parent.isValid():
            depth += 1
            parent = parent.parent()
        tx = 22 + depth * int(view.indentation())

        # 名称颜色：优先使用条目自身设置的前景色（标签色 / 弱化色）
        brush = index.data(Qt.ItemDataRole.ForegroundRole)
        color = brush.color() if isinstance(brush, QBrush) else QColor(theme.TEXT)
        if selected:
            color = QColor(theme.ACCENT)
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(13)
        painter.setFont(font)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")

        # 数量
        count_index = index.siblingAtColumn(1)
        count_text = str(count_index.data(Qt.ItemDataRole.DisplayRole) or "")
        count_width = 0
        if count_text:
            count_font = QFont("Microsoft YaHei UI")
            count_font.setPixelSize(12)
            metrics_c = QFontMetrics(count_font)
            count_width = metrics_c.horizontalAdvance(count_text)
            cbrush = count_index.data(Qt.ItemDataRole.ForegroundRole)
            ccolor = cbrush.color() if isinstance(cbrush, QBrush) else QColor(theme.MUTED)
            painter.setFont(count_font)
            painter.setPen(QColor(theme.ACCENT) if selected else ccolor)
            painter.drawText(QRect(vw - 18 - count_width, y, count_width, h),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             count_text)

        painter.setFont(font)
        painter.setPen(color)
        available = max(20, vw - 18 - (count_width + 10 if count_text else 0) - tx)
        metrics = QFontMetrics(font)
        shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, available)
        painter.drawText(QRect(tx, y, available, h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
        painter.restore()


class Sidebar(QTreeWidget):
    specActivated = Signal(dict)
    actionRequested = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(18)
        self.setAnimated(False)
        self.setUniformRowHeights(False)
        self.setExpandsOnDoubleClick(False)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setItemDelegate(SidebarDelegate(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(1, 48)
        self._items_by_key: dict[str, QTreeWidgetItem] = {}
        self._current_key = "all"
        self._suppress = False
        self.expanded_years: set[str] = set()
        self._last_latest_year: str | None = None
        self.currentItemChanged.connect(self._on_current_changed)
        self.itemExpanded.connect(self._on_expanded)
        self.itemCollapsed.connect(self._on_collapsed)
        self.customContextMenuRequested.connect(self._on_context_menu)

    # ---------- 构建 ----------
    def _section(self, title: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([title, ""])
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold)
        item.setFont(0, font)
        item.setForeground(0, QColor(theme.MUTED_DIM))
        item.setSizeHint(0, QSize(0, 32))
        self.addTopLevelItem(item)
        return item

    def _leaf(self, text: str, count: int | str | None, spec: dict[str, Any],
              color: str | None = None, muted: bool = False, tooltip: str | None = None,
              height: int = 33) -> QTreeWidgetItem:
        count_text = f"{count:,}" if isinstance(count, int) else (count or "")
        item = QTreeWidgetItem([text, count_text])
        item.setData(0, ROLE_SPEC, spec)
        item.setSizeHint(0, QSize(0, height))
        item.setForeground(0, QColor(color or (theme.MUTED if muted else theme.TEXT)))
        item.setForeground(1, QColor(theme.MUTED_DIM if muted else theme.MUTED))
        item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setToolTip(0, tooltip or text.strip())
        self.addTopLevelItem(item)
        if "action" not in spec:
            key = spec_key(spec)
            item.setData(0, ROLE_KEY, key)
            self._items_by_key[key] = item
        return item

    def rebuild(
        self,
        counts: dict[str, int],
        timeline: tuple[list[tuple[str, int]], dict[tuple[str, str], int]],
        albums: list[Album],
        tags: list[Tag],
        selected_key: str,
    ) -> None:
        self._suppress = True
        self.blockSignals(True)
        self.clear()
        self._items_by_key = {}

        self._section("照片库")
        self._leaf("▦  全部照片", counts.get("all", 0), {"view": "all"}, tooltip="照片库中的全部照片")
        self._leaf("★  收藏", counts.get("favorites", 0), {"view": "favorites"}, tooltip="标记为收藏的照片")
        self._leaf("◷  最近导入", counts.get("recent", 0), {"view": "recent"}, tooltip="最近 30 天导入的照片")
        missing = counts.get("missing", 0)
        self._leaf(
            "◌  缺失文件", missing, {"view": "missing"},
            color="#B45A4F" if missing else None,
            muted=missing == 0,
            tooltip="扫描时找不到原文件（被移动、改名或删除）的照片",
        )
        self._leaf(
            "▤  我的书架", len(albums), {"view": "bookshelf"},
            color=theme.ACCENT,
            tooltip="我的书架：每一本都是你亲手分的类，点击查看书架并编辑封面",
        )

        years, months = timeline
        if years:
            self._section("时间轴")
            latest = years[0][0]
            if latest != self._last_latest_year:
                self.expanded_years.add(latest)
                self._last_latest_year = latest
            for year, total in years:
                spec = {"view": "timeline", "year": year}
                key = f"timeline:{year}:"
                item = QTreeWidgetItem([f"{year}年", f"{total:,}"])
                item.setData(0, ROLE_SPEC, spec)
                item.setData(0, ROLE_KEY, key)
                item.setSizeHint(0, QSize(0, 33))
                item.setForeground(0, QColor(theme.TEXT))
                item.setForeground(1, QColor(theme.MUTED))
                item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setToolTip(0, f"查看 {year} 年的全部照片")
                self.addTopLevelItem(item)
                self._items_by_key[key] = item
                for (y, m), count in sorted(months.items(), reverse=True):
                    if y != year:
                        continue
                    mspec = {"view": "timeline", "year": year, "month": m}
                    mkey = f"timeline:{year}:{int(m)}"
                    child = QTreeWidgetItem([f"{int(m)}月", f"{count:,}"])
                    child.setData(0, ROLE_SPEC, mspec)
                    child.setData(0, ROLE_KEY, mkey)
                    child.setSizeHint(0, QSize(0, 31))
                    child.setForeground(0, QColor("#4A4037"))
                    child.setForeground(1, QColor(theme.MUTED))
                    child.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    item.addChild(child)
                    self._items_by_key[mkey] = child
                item.setExpanded(True)

        self._section("书籍")
        for album in albums:
            self._leaf(
                f"▣  {album.name}", album.count,
                {"view": "album", "album_id": album.id},
                tooltip=f"书籍：{album.name}（{album.count} 张）",
            )
        self._leaf("＋  新建书籍", "", {"action": "new_album"}, muted=True, tooltip="新建一本书，用来按自己的方式分类照片")

        self._section("标签")
        for tag in tags:
            self._leaf(
                f"●  {tag.name}", tag.count,
                {"view": "tag", "tag_id": tag.id},
                color=tag.color,
                tooltip=f"标签：{tag.name}（{tag.count} 张）",
            )
        self._leaf("＋  新建标签", "", {"action": "new_tag"}, muted=True, tooltip="创建一个新标签")

        self._current_key = selected_key
        item = self._items_by_key.get(selected_key) or self._items_by_key.get("all")
        if item is not None:
            self.setCurrentItem(item)
            self.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)
            self._current_key = item.data(0, ROLE_KEY) or "all"
        self._suppress = False
        self.blockSignals(False)

    # ---------- 选中 ----------
    def current_key(self) -> str:
        return self._current_key

    def select_key(self, key: str) -> bool:
        item = self._items_by_key.get(key)
        if item is None:
            return False
        self._suppress = True
        self.setCurrentItem(item)
        self.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)
        self._suppress = False
        self._current_key = key
        return True

    def _on_current_changed(self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None) -> None:
        if self._suppress or current is None:
            return
        spec = current.data(0, ROLE_SPEC)
        if not isinstance(spec, dict):
            return
        if "action" in spec:
            # 先恢复原来的选中项，再执行动作（动作可能弹出对话框）
            self.select_key(self._current_key)
            self.actionRequested.emit(str(spec["action"]), spec.get("id"))
            return
        self._current_key = str(current.data(0, ROLE_KEY) or "all")
        self.specActivated.emit(dict(spec))

    def _on_expanded(self, item: QTreeWidgetItem) -> None:
        if self._suppress:
            return
        spec = item.data(0, ROLE_SPEC)
        if isinstance(spec, dict) and spec.get("view") == "timeline":
            self.expanded_years.add(str(spec.get("year")))

    def _on_collapsed(self, item: QTreeWidgetItem) -> None:
        if self._suppress:
            return
        spec = item.data(0, ROLE_SPEC)
        if isinstance(spec, dict) and spec.get("view") == "timeline":
            self.expanded_years.discard(str(spec.get("year")))

    # ---------- 右键菜单 ----------
    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.itemAt(pos)
        if item is None:
            return
        spec = item.data(0, ROLE_SPEC)
        if not isinstance(spec, dict) or "action" in spec:
            return
        view = spec.get("view")
        if view not in ("album", "tag"):
            return
        menu = QMenu(self)
        if view == "album":
            cover = menu.addAction("编辑封面…")
            rename = menu.addAction("重命名书籍")
            menu.addSeparator()
            delete = menu.addAction("删除书籍")
        else:
            cover = None
            rename = menu.addAction("重命名标签")
            delete = menu.addAction("删除标签")
        chosen = menu.exec(self.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if cover is not None and chosen is cover:
            self.actionRequested.emit("edit_cover_album", spec.get("album_id"))
        elif chosen is rename:
            self.actionRequested.emit(f"rename_{view}", spec.get("album_id") if view == "album" else spec.get("tag_id"))
        elif chosen is delete:
            self.actionRequested.emit(f"delete_{view}", spec.get("album_id") if view == "album" else spec.get("tag_id"))
