"""虚拟化缩略图网格：QListView + 自绘卡片 + 异步缩略图。"""
from __future__ import annotations

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPoint, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QAbstractItemView, QFrame, QListView

from ..domain.models import Photo
from .photo_model import PhotoCardDelegate, PhotoListModel
from .workers import ImageProvider

TARGET_CELL_W = 198
CELL_H = 216


class PhotoGrid(QListView):
    selectionChanged = Signal()

    def __init__(self, provider: ImageProvider, parent=None):
        super().__init__(parent)
        self.provider = provider
        self.setObjectName("photoGrid")
        self._model = PhotoListModel(self)
        self.setModel(self._model)
        self._delegate = PhotoCardDelegate(self)
        self.setItemDelegate(self._delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        # 让视图透明，露出下层画廊墙面（GalleryPane 的暖纸渐变与柔光）
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
        self.setPalette(palette)
        self.viewport().setAutoFillBackground(False)
        self.setAutoFillBackground(False)
        self.hover_row = -1
        self._selection_pending = False
        self.verticalScrollBar().setSingleStep(64)
        self.provider.ready.connect(self._on_image_ready)
        self.selectionModel().selectionChanged.connect(self._schedule_selection)
        self.selectionModel().currentChanged.connect(self._schedule_selection)

    # ---------- 数据 ----------
    def set_photos(self, photos: list[Photo], keep_scroll: bool = False) -> None:
        bar = self.verticalScrollBar()
        saved = bar.value()
        self.hover_row = -1
        self._model.reset_photos(photos)
        self.clearSelection()
        self.setCurrentIndex(QModelIndex())
        if keep_scroll:
            QTimer.singleShot(0, lambda: bar.setValue(min(saved, bar.maximum())))
        else:
            bar.setValue(0)

    def photo_at(self, row: int) -> Photo | None:
        return self._model.photo(row)

    def photos(self) -> list[Photo]:
        return self._model.photos()

    def selected_photos(self) -> list[Photo]:
        rows = sorted({i.row() for i in self.selectionModel().selectedIndexes()})
        return [p for r in rows if (p := self._model.photo(r)) is not None]

    def selected_ids(self) -> list[int]:
        return [p.id for p in self.selected_photos()]

    def current_photo(self) -> Photo | None:
        idx = self.currentIndex()
        if idx.isValid():
            return self._model.photo(idx.row())
        return None

    def select_ids(self, ids: list[int]) -> None:
        sm = self.selectionModel()
        sm.blockSignals(True)
        sm.clearSelection()
        sm.setCurrentIndex(QModelIndex(), QItemSelectionModel.SelectionFlag.NoUpdate)
        first: QModelIndex | None = None
        rows = sorted(r for i in ids if (r := self._model.row_of(i)) >= 0)
        for row in rows:
            idx = self._model.index(row, 0)
            sm.select(
                idx,
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
            )
            if first is None:
                first = idx
        if first is not None:
            sm.setCurrentIndex(first, QItemSelectionModel.SelectionFlag.NoUpdate)
        sm.blockSignals(False)
        self._schedule_selection()

    # ---------- 选择信号（合并多次触发） ----------
    def _schedule_selection(self, *args) -> None:
        if not self._selection_pending:
            self._selection_pending = True
            QTimer.singleShot(0, self._emit_selection)

    def _emit_selection(self) -> None:
        self._selection_pending = False
        self.selectionChanged.emit()

    # ---------- 缩略图刷新 ----------
    def _on_image_ready(self, key: str) -> None:
        self.viewport().update()

    # ---------- 布局 ----------
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_grid()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_grid()

    def _update_grid(self) -> None:
        width = self.viewport().width()
        if width <= 0:
            return
        cols = max(1, (width + 12) // TARGET_CELL_W)
        cell_w = max(150, width // cols)
        self.setGridSize(QSize(cell_w, CELL_H))

    # ---------- 悬停 ----------
    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        index = self.indexAt(event.position().toPoint())
        row = index.row() if index.isValid() else -1
        if row != self.hover_row:
            old = self.hover_row
            self.hover_row = row
            for r in (old, row):
                if r >= 0:
                    self.update(self._model.index(r, 0))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        old = self.hover_row
        self.hover_row = -1
        if old >= 0:
            self.update(self._model.index(old, 0))
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        index = self.indexAt(event.position().toPoint())
        if not index.isValid() and event.button() == Qt.MouseButton.LeftButton:
            # 点击空白处取消选择
            self.clearSelection()
            self.setCurrentIndex(QModelIndex())
        super().mousePressEvent(event)
