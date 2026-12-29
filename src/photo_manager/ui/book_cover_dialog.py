"""「编辑封面」对话框：用户手动选择封面来源、拖动取景、缩放、选择书脊颜色。"""
from __future__ import annotations

import os
import warnings

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..config import AppPaths
from ..domain.models import Album, Photo
from ..services.collections import Collections
from ..services.library import Library
from . import theme
from .book_cover import (
    SPINE_COLORS,
    BookCoverPreview,
    BookCoverVisual,
    pixmap_from_image_file,
    resolve_book_cover,
)
from .widgets import FlowLayout
from .workers import ImageProvider

IMAGE_FILTER = "图片文件 (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.heic *.heif);;所有文件 (*.*)"


class CoverPhotoStrip(QListWidget):
    """书内照片选择条：单击一张，立刻在左侧预览中看到它成为封面。"""

    def __init__(self, provider: ImageProvider, parent: QWidget | None = None):
        super().__init__(parent)
        self.provider = provider
        self._key_items: dict[str, QListWidgetItem] = {}
        self.setObjectName("coverPhotoStrip")
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(False)
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setIconSize(QSize(76, 58))
        self.setGridSize(QSize(88, 74))
        self.setFixedHeight(92)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setEditTriggers(QListWidget.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.provider.ready.connect(self._on_ready)

    def set_photos(self, photos: list[Photo], selected_id: int | None) -> None:
        self.blockSignals(True)
        self.clear()
        self._key_items = {}
        for photo in photos:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, photo.id)
            item.setToolTip(f"{photo.filename}\n{photo.taken_at or ''}")
            pm = self.provider.cached(photo.thumb_key)
            if pm is not None:
                item.setIcon(QIcon(pm))
            else:
                item.setText("…")
                self.provider.request(photo)
            self.addItem(item)
            if photo.thumb_key:
                self._key_items[photo.thumb_key] = item
            if selected_id is not None and photo.id == selected_id:
                self.setCurrentItem(item)
        self.blockSignals(False)

    def _on_ready(self, key: str) -> None:
        item = self._key_items.get(key)
        if item is None:
            return
        pm = self.provider.cached(key)
        if pm is not None:
            item.setIcon(QIcon(pm))
            item.setText("")


class BookCoverDialog(QDialog):
    def __init__(
        self,
        library: Library,
        collections: Collections,
        thumbs: ImageProvider,
        previews: ImageProvider,
        album: Album,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.lib = library
        self.collections = collections
        self.thumbs = thumbs
        self.previews = previews
        fresh = library.collections_repo.get_album(album.id)
        self.album: Album = fresh or album
        self.photos: list[Photo] = collections.photos_in_album(self.album.id)
        self.saved_album: Album | None = None
        self._updating = False
        self._updating_strip = False

        resolved = resolve_book_cover(library, self.album, self.photos)
        # 初始来源：按当前保存且仍可用的设定；不可用时回到自动
        if self.album.cover_mode == "custom" and resolved.effective_mode == "custom":
            self._mode = "custom"
        elif self.album.cover_mode == "photo" and resolved.effective_mode == "photo":
            self._mode = "photo"
        else:
            self._mode = "auto"
        valid_photo_ids = {p.id for p in self.photos}
        if self.album.cover_photo_id in valid_photo_ids:
            self._photo_id: int | None = self.album.cover_photo_id
        else:
            self._photo_id = self.photos[0].id if self.photos else None
        self._pending_custom_source: str | None = None
        self._existing_custom_path: str | None = (
            self.album.cover_image_path
            if self.album.cover_image_path and os.path.isfile(self.album.cover_image_path)
            else None
        )
        self._custom_preview_pixmap: QPixmap | None = None
        self._custom_selected_name: str | None = None
        # 取景初始值
        self._fx = max(0.0, min(1.0, float(self.album.cover_focus_x)))
        self._fy = max(0.0, min(1.0, float(self.album.cover_focus_y)))
        self._zoom = max(1.0, min(3.0, float(self.album.cover_zoom)))
        if self._mode == "auto" and self.album.cover_mode != "auto":
            # 原设定封面已失效，按自动封面默认取景
            self._fx, self._fy, self._zoom = 0.5, 0.5, 1.0
        self._spine_color = (self.album.spine_color or SPINE_COLORS[0][0]).upper()
        try:
            self._spine_color = QColor(self._spine_color).name().upper()
        except Exception:
            self._spine_color = SPINE_COLORS[0][0]
        self._photo_key: str | None = None
        self._photo_for_preview: Photo | None = None

        self.setWindowTitle(f"编辑封面 · 《{self.album.name}》")
        self.resize(1000, 720)
        self.setMinimumSize(920, 650)
        self._build_ui()
        self._apply_mode_visibility()
        self._refresh_preview()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel(f"编辑封面 · 《{self.album.name}》")
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        header.addWidget(title)
        sub = QLabel("这本书长什么样，由你决定。选好封面并调整取景后保存，它就会以新封面立在书架上。")
        sub.setObjectName("mutedLabel")
        sub.setWordWrap(True)
        header.addWidget(sub)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(22)
        # ---------- 左：实时预览 ----------
        left = QVBoxLayout()
        left.setSpacing(8)
        self.preview = BookCoverPreview(self, interactive=True, height=524)
        left.addWidget(self.preview)
        self.preview_caption = QLabel("")
        self.preview_caption.setObjectName("mutedLabel")
        self.preview_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.preview_caption)
        body.addLayout(left, 0)

        # ---------- 右：可滚动设置区 ----------
        right_wrap = QWidget()
        rw = QVBoxLayout(right_wrap)
        rw.setContentsMargins(0, 0, 0, 0)
        rw.setSpacing(12)
        self.right_scroll = QScrollArea()
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.right_scroll.setMinimumWidth(360)
        self.right_content = QWidget()
        cv = QVBoxLayout(self.right_content)
        cv.setContentsMargins(0, 0, 8, 0)
        cv.setSpacing(12)

        # 封面来源
        sec1 = QLabel("封面来源")
        sec1.setObjectName("sectionTitle")
        cv.addWidget(sec1)
        self.rb_auto = QRadioButton("自动：取这本书里的第一张照片")
        self.rb_photo = QRadioButton(
            f"从这本书的照片里选一张（{len(self.photos)} 张）" if self.photos else "从这本书的照片里选一张（书中还没有照片）"
        )
        self.rb_custom = QRadioButton("上传一张自己的图片")
        for rb in (self.rb_auto, self.rb_photo, self.rb_custom):
            rb.setCursor(Qt.CursorShape.PointingHandCursor)
            cv.addWidget(rb)
        self.rb_photo.setEnabled(bool(self.photos))
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for i, rb in enumerate((self.rb_auto, self.rb_photo, self.rb_custom)):
            self.mode_group.addButton(rb, i)
        self.mode_group.idClicked.connect(self._on_mode_clicked)

        # 书内照片选择条（photo 模式显示）
        self.photo_box = QWidget()
        pb = QVBoxLayout(self.photo_box)
        pb.setContentsMargins(0, 0, 0, 0)
        pb.setSpacing(6)
        self.photo_strip = CoverPhotoStrip(self.thumbs)
        self.photo_strip.set_photos(self.photos, self._photo_id)
        self.photo_strip.currentItemChanged.connect(self._on_strip_changed)
        pb.addWidget(self.photo_strip)
        hint_strip = QLabel("单击缩略图即可把它设为封面；封面上的拖动取景会保留到这里。")
        hint_strip.setObjectName("tipLabel")
        hint_strip.setWordWrap(True)
        pb.addWidget(hint_strip)
        cv.addWidget(self.photo_box)

        # 自定义图片（custom 模式显示）
        self.custom_box = QWidget()
        cb = QVBoxLayout(self.custom_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(6)
        row_c = QHBoxLayout()
        row_c.setSpacing(8)
        self.btn_choose_image = QPushButton("选择图片…")
        self.btn_choose_image.setObjectName("smallButton")
        self.btn_choose_image.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_choose_image.clicked.connect(self._choose_custom_file)
        row_c.addWidget(self.btn_choose_image)
        self.custom_name_label = QLabel("")
        self.custom_name_label.setObjectName("tipLabel")
        self.custom_name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row_c.addWidget(self.custom_name_label, 1)
        cb.addLayout(row_c)
        hint_custom = QLabel("支持 JPG / PNG / WebP / TIFF / HEIC；图片会另存一份到拾光的数据目录作为本书封面，不会修改你的原图。")
        hint_custom.setObjectName("tipLabel")
        hint_custom.setWordWrap(True)
        cb.addWidget(hint_custom)
        cv.addWidget(self.custom_box)

        sep1 = QFrame()
        sep1.setFixedHeight(1)
        sep1.setStyleSheet("background: #EFE5D7; border: none;")
        cv.addWidget(sep1)

        # 书脊颜色
        sec2 = QLabel("书脊布料颜色")
        sec2.setObjectName("sectionTitle")
        cv.addWidget(sec2)
        self.swatch_host = QWidget()
        self.swatch_flow = FlowLayout(self.swatch_host, h_spacing=8, v_spacing=8)
        palette = list(SPINE_COLORS)
        if self._spine_color not in {c.upper() for c, _ in palette}:
            palette.append((self._spine_color, "自定义"))
        self._swatch_buttons: dict[str, QPushButton] = {}
        self._swatch_group = QButtonGroup(self)
        self._swatch_group.setExclusive(True)
        for color_hex, color_name in palette:
            btn = QPushButton(self.swatch_host)
            btn.setCheckable(True)
            btn.setFixedSize(32, 32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(color_name)
            btn.setStyleSheet(
                "QPushButton { background-color: %s; border: 2px solid rgba(92, 72, 50, 70); border-radius: 9px; }"
                "QPushButton:hover { border: 2px solid #FFFDF9; }"
                "QPushButton:checked { border: 3px solid #2E2822; }" % color_hex
            )
            btn.setChecked(color_hex.upper() == self._spine_color)
            btn.clicked.connect(lambda checked=False, c=color_hex.upper(): self._on_spine_color(c))
            self._swatch_group.addButton(btn)
            self._swatch_buttons[color_hex.upper()] = btn
            self.swatch_flow.addWidget(btn)
        cv.addWidget(self.swatch_host)
        self.spine_name_label = QLabel("")
        self.spine_name_label.setObjectName("mutedLabel")
        cv.addWidget(self.spine_name_label)

        sep2 = QFrame()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet("background: #EFE5D7; border: none;")
        cv.addWidget(sep2)

        # 取景缩放
        sec3 = QLabel("取景与缩放")
        sec3.setObjectName("sectionTitle")
        cv.addWidget(sec3)
        zoom_row = QHBoxLayout()
        zoom_row.setSpacing(10)
        zl = QLabel("缩放")
        zl.setObjectName("metaKey")
        zoom_row.addWidget(zl)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(100, 300)
        self.zoom_slider.setSingleStep(5)
        self.zoom_slider.setPageStep(20)
        self.zoom_slider.setValue(int(round(self._zoom * 100)))
        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        zoom_row.addWidget(self.zoom_slider, 1)
        self.zoom_value_label = QLabel("")
        self.zoom_value_label.setObjectName("metaValue")
        self.zoom_value_label.setFixedWidth(52)
        self.zoom_value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        zoom_row.addWidget(self.zoom_value_label)
        cv.addLayout(zoom_row)
        self.reset_framing_btn = QPushButton("复位取景")
        self.reset_framing_btn.setObjectName("smallButton")
        self.reset_framing_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_framing_btn.clicked.connect(self._reset_framing)
        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        reset_row.addWidget(self.reset_framing_btn)
        cv.addLayout(reset_row)
        self.framing_hint = QLabel("")
        self.framing_hint.setObjectName("tipLabel")
        self.framing_hint.setWordWrap(True)
        cv.addWidget(self.framing_hint)
        cv.addStretch(1)
        self.right_scroll.setWidget(self.right_content)
        rw.addWidget(self.right_scroll)
        body.addWidget(right_wrap, 1)
        root.addLayout(body, 1)

        # 底部按钮
        footer = QHBoxLayout()
        footer.addStretch(1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        footer.addWidget(btn_cancel)
        self.btn_save = QPushButton("保存封面")
        self.btn_save.setObjectName("primaryButton")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save)
        footer.addWidget(self.btn_save)
        root.addLayout(footer)

        # 初始选中来源
        self._set_mode_radio(self._mode)
        self._update_spine_label()
        self.previews.ready.connect(self._on_preview_ready)

    # ------------------------------------------------------------------
    def _set_mode_radio(self, mode: str) -> None:
        rb = {"auto": self.rb_auto, "photo": self.rb_photo, "custom": self.rb_custom}[mode]
        self._updating = True
        rb.setChecked(True)
        self._updating = False

    def _apply_mode_visibility(self) -> None:
        self.photo_box.setVisible(self._mode == "photo")
        self.custom_box.setVisible(self._mode == "custom")
        if self._mode == "custom" and self._pending_custom_source:
            self.custom_name_label.setText(f"已选择：{os.path.basename(self._pending_custom_source)}")
        elif self._mode == "custom" and self._existing_custom_path:
            self.custom_name_label.setText(f"当前封面：{os.path.basename(self._existing_custom_path)}")
        elif self._mode == "custom":
            self.custom_name_label.setText("还没有选择图片")
        if self._mode == "photo" and self._photo_id is not None:
            self._updating_strip = True
            for i in range(self.photo_strip.count()):
                item = self.photo_strip.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == self._photo_id:
                    self.photo_strip.setCurrentItem(item)
                    break
            self._updating_strip = False

    def _on_mode_clicked(self, button_id: int) -> None:
        if self._updating:
            return
        self._capture_framing()
        self._mode = {0: "auto", 1: "photo", 2: "custom"}[button_id]
        if self._mode == "photo" and self._photo_id is None and self.photos:
            self._photo_id = self.photos[0].id
        self._apply_mode_visibility()
        self._refresh_preview()

    def _capture_framing(self) -> None:
        v = self.preview.visual()
        self._fx = max(0.0, min(1.0, v.focus_x))
        self._fy = max(0.0, min(1.0, v.focus_y))
        self._zoom = max(1.0, min(3.0, v.zoom))

    def _photo_by_id(self, pid: int | None) -> Photo | None:
        if pid is None:
            return None
        return next((p for p in self.photos if p.id == pid), None)

    def _current_custom_pixmap(self) -> QPixmap | None:
        if self._custom_preview_pixmap is not None:
            return self._custom_preview_pixmap
        if self._existing_custom_path:
            pm = QPixmap(self._existing_custom_path)
            if not pm.isNull():
                self._custom_preview_pixmap = pm
                return pm
        return None

    def _preview_photo(self) -> Photo | None:
        if self._mode == "auto":
            return self.photos[0] if self.photos else None
        if self._mode == "photo":
            return self._photo_by_id(self._photo_id)
        return None

    def _refresh_preview(self) -> None:
        self._updating = True
        image: QPixmap | None = None
        self._photo_key = None
        self._photo_for_preview = None
        caption = "布面封面 · 选择合适的书脊颜色，更好看"
        ready_caption = "实时预览 · 在封面上按住拖动可以调整取景位置"
        if self._mode in ("auto", "photo"):
            photo = self._preview_photo()
            if photo is not None:
                self._photo_for_preview = photo
                self._photo_key = photo.thumb_key
                pm = self.previews.cached(photo.thumb_key)
                if pm is None:
                    self.previews.request(photo)
                    caption = "正在载入照片预览…"
                else:
                    image = pm
                    caption = ready_caption
            else:
                caption = "这本书目前还没有照片，先显示布面封面"
        elif self._mode == "custom":
            pm = self._current_custom_pixmap()
            if pm is not None:
                image = pm
                caption = ready_caption
            else:
                caption = "还没有选择图片 · 点击右侧「选择图片…」"
        visual = BookCoverVisual(
            title=self.album.name,
            spine_color=self._spine_color,
            subtitle=f"{len(self.photos)} 张照片" if self.photos else "空书 · 待收录",
            image=image,
            focus_x=self._fx,
            focus_y=self._fy,
            zoom=self._zoom,
        )
        self.preview.set_visual(visual)
        has_image = visual.has_image
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setRange(100, 300)
        self.zoom_slider.setValue(int(round(self._zoom * 100)))
        self.zoom_slider.blockSignals(False)
        self.zoom_slider.setEnabled(has_image)
        self.zoom_value_label.setText(f"{self._zoom:.2f}×")
        self.zoom_value_label.setEnabled(has_image)
        self.reset_framing_btn.setEnabled(has_image)
        if has_image:
            self.framing_hint.setText("在左侧封面上按住拖动可以调整取景位置；拖动滑块可放大或缩小。")
        else:
            self.framing_hint.setText("布面封面无法调整取景；选择带照片的封面或上传图片后可拖动取景。")
        self.preview_caption.setText(caption)
        self._updating = False

    def _on_preview_ready(self, key: str) -> None:
        if self._mode in ("auto", "photo") and self._photo_key == key:
            pm = self.previews.cached(key)
            if pm is not None:
                self._capture_framing()
                self._refresh_preview()

    def _on_strip_changed(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if self._updating_strip or self._mode != "photo" or current is None:
            return
        pid = int(current.data(Qt.ItemDataRole.UserRole))
        if pid != self._photo_id:
            self._photo_id = pid
            self._fx, self._fy, self._zoom = 0.5, 0.5, 1.0
            self._refresh_preview()

    def _choose_custom_file(self) -> None:
        start = os.path.dirname(self._pending_custom_source or self._existing_custom_path or "")
        path, _ = QFileDialog.getOpenFileName(self, "选择封面图片", start, IMAGE_FILTER)
        if not path:
            return
        pm = pixmap_from_image_file(path, max_side=1600)
        if pm is None or pm.isNull():
            QMessageBox.warning(self, "无法读取图片", "这张图片无法读取，请换一张 JPG / PNG / WebP / TIFF / HEIC 图片。")
            return
        self._pending_custom_source = path
        self._custom_preview_pixmap = pm
        self._custom_selected_name = os.path.basename(path)
        self._fx, self._fy, self._zoom = 0.5, 0.5, 1.0
        self._apply_mode_visibility()
        self._refresh_preview()

    def _on_spine_color(self, color_hex: str) -> None:
        self._spine_color = color_hex.upper()
        self._capture_framing()
        self._update_spine_label()
        self._refresh_preview()

    def _update_spine_label(self) -> None:
        name = dict((c.upper(), n) for c, n in SPINE_COLORS).get(self._spine_color, "自定义")
        self.spine_name_label.setText(f"当前：{name} {self._spine_color}")

    def _on_zoom_changed(self, value: int) -> None:
        if self._updating:
            return
        self._capture_framing()
        self._zoom = max(1.0, min(3.0, value / 100.0))
        self.zoom_value_label.setText(f"{self._zoom:.2f}×")
        v = self.preview.visual()
        v.zoom = self._zoom
        self.preview.update()

    def _reset_framing(self) -> None:
        self._fx, self._fy, self._zoom = 0.5, 0.5, 1.0
        self._refresh_preview()

    # ------------------------------------------------------------------
    def _save(self) -> None:
        self._capture_framing()
        mode = self._mode
        if mode == "photo" and self._photo_by_id(self._photo_id) is None:
            QMessageBox.warning(self, "还不能保存", "请先从这本书的照片里选择一张作为封面。")
            return
        if mode == "custom" and not self._pending_custom_source and not (
            self._existing_custom_path and os.path.isfile(self._existing_custom_path)
        ):
            QMessageBox.warning(self, "还不能保存", "请先点击「选择图片…」挑一张封面图片。")
            return
        try:
            updated = self.collections.apply_book_cover(
                self.album.id,
                mode=mode,
                photo_id=self._photo_id if mode == "photo" else None,
                custom_source=self._pending_custom_source if mode == "custom" else None,
                existing_path=self._existing_custom_path if mode == "custom" else None,
                focus_x=self.preview.visual().focus_x,
                focus_y=self.preview.visual().focus_y,
                zoom=self.preview.visual().zoom,
                spine_color=self._spine_color,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "无法保存封面", str(exc))
            return
        except Exception as exc:  # 磁盘等意外问题
            QMessageBox.warning(self, "无法保存封面", f"保存封面时出了点问题：{exc}")
            return
        self.saved_album = updated
        self.accept()

    def done(self, result: int) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.previews.ready.disconnect(self._on_preview_ready)
        except (RuntimeError, TypeError):
            pass
        super().done(result)
