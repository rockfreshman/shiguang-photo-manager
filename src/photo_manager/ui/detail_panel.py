"""右侧详情面板：概览 / 单张详情 / 多选摘要。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..domain import rules
from ..domain.models import Album, Photo
from ..services.library import Library
from . import theme
from .book_cover import BookCoverPreview, ResolvedCover, resolve_book_cover
from .widgets import FlowLayout, ImageBox, StarRating
from .workers import ImageProvider


def _dot_icon(color: str, size: int = 10) -> QIcon:
    pm = QPixmap(size + 4, size + 4)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(2, 2, size, size)
    p.end()
    return QIcon(pm)


def _chip(text: str, color: str, background_alpha: int = 30, border_alpha: int = 82) -> QLabel:
    c = QColor(color)
    label = QLabel(text)
    label.setStyleSheet(
        f"color: {color}; background-color: rgba({c.red()}, {c.green()}, {c.blue()}, {background_alpha});"
        f"border: 1px solid rgba({c.red()}, {c.green()}, {c.blue()}, {border_alpha});"
        "border-radius: 10px; padding: 3px 9px; font-size: 12px;"
    )
    label.setSizePolicy(label.sizePolicy().horizontalPolicy(), label.sizePolicy().verticalPolicy())
    return label


class DetailPanel(QFrame):
    openViewerRequested = Signal()
    openFileRequested = Signal()
    revealRequested = Signal()
    relinkRequested = Signal()
    favoriteToggled = Signal(bool)
    ratingChanged = Signal(int)
    tagToggleRequested = Signal(int, bool)
    createTagRequested = Signal()
    albumToggleRequested = Signal(int, bool)
    createAlbumRequested = Signal()
    editBookCoverRequested = Signal(int)
    openBookRequested = Signal(int)
    renameBookRequested = Signal(int)
    deleteBookRequested = Signal(int)

    def __init__(self, library: Library, preview_provider: ImageProvider, parent=None):
        super().__init__(parent)
        self.setObjectName("detailPanel")
        self.setMinimumWidth(300)
        self.setMaximumWidth(380)
        self.lib = library
        self.repo = library.collections_repo
        self.provider = preview_provider
        self._photo: Photo | None = None
        self._photos: list[Photo] = []
        self._photo_key: str | None = None
        self._book: Album | None = None
        self._book_key: str | None = None
        self._book_resolved: ResolvedCover | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 12)
        outer.setSpacing(8)
        self.heading = QLabel("照片详情")
        self.heading.setObjectName("sectionTitle")
        outer.addWidget(self.heading)
        self.stack = QStackedWidget(self)
        outer.addWidget(self.stack, 1)
        self._build_overview()
        self._build_single()
        self._build_multi()
        self._build_book()
        self.provider.ready.connect(self._on_preview_ready)
        self.set_photos([])

    # ---------- 工具 ----------
    @staticmethod
    def _scroll(widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(widget)
        return area

    # ---------- 概览页 ----------
    def _build_overview(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 2, 4, 4)
        v.setSpacing(10)
        title = QLabel("照片库概览")
        title.setStyleSheet("font-size: 17px; font-weight: 700;")
        v.addWidget(title)
        desc = QLabel("选择一张照片，在这里查看大图预览与拍摄参数。")
        desc.setObjectName("mutedLabel")
        desc.setWordWrap(True)
        v.addWidget(desc)
        v.addSpacing(4)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self._stat_labels: dict[str, QLabel] = {}
        stats = [("all", "照片总数"), ("raw", "RAW 照片"), ("jpeg", "JPEG 照片"), ("favorites", "收藏")]
        for idx, (key, caption) in enumerate(stats):
            card = QFrame()
            card.setObjectName("statCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(12, 10, 12, 10)
            cv.setSpacing(2)
            value = QLabel("0")
            value.setObjectName("statValue")
            name = QLabel(caption)
            name.setObjectName("statName")
            cv.addWidget(value)
            cv.addWidget(name)
            grid.addWidget(card, idx // 2, idx % 2)
            self._stat_labels[key] = value
        v.addLayout(grid)
        self._overview_extra = QLabel("")
        self._overview_extra.setObjectName("mutedLabel")
        self._overview_extra.setWordWrap(True)
        self._overview_extra.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v.addWidget(self._overview_extra)

        v.addSpacing(6)
        src_title = QLabel("已导入的文件夹")
        src_title.setObjectName("sectionTitle")
        v.addWidget(src_title)
        self._overview_sources = QLabel("尚未导入任何文件夹")
        self._overview_sources.setObjectName("tipLabel")
        self._overview_sources.setWordWrap(True)
        self._overview_sources.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._overview_sources.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self._overview_sources)
        v.addSpacing(6)
        tip = QLabel(
            "小提示\n"
            "· 导入只建立索引，不移动、不修改原文件\n"
            "· 按 F 收藏，数字 1–5 评分，Enter 查看大图\n"
            "· 整理照片前先预览，移动后可随时撤销\n"
            "· RAW 文件可直接浏览，无需先转 JPEG"
        )
        tip.setObjectName("tipLabel")
        tip.setWordWrap(True)
        v.addWidget(tip)
        v.addStretch(1)
        self.stack.addWidget(self._scroll(w))

    def set_overview(self, counts: dict[str, int], sources: list[str]) -> None:
        for key, label in self._stat_labels.items():
            value = counts.get(key, 0)
            label.setText(f"{value:,}" if value >= 10000 else str(value))
        parts = [f"共占用 {rules.format_bytes(counts.get('total_size', 0))}"]
        if counts.get("other"):
            parts.append(f"其他格式 {counts['other']} 张")
        if counts.get("missing"):
            parts.append(f"缺失文件 {counts['missing']} 张")
        self._overview_extra.setText(" · ".join(parts))
        self._overview_sources.setText("\n".join(f"· {s}" for s in sources) if sources else "尚未导入任何文件夹")

    # ---------- 单张详情页 ----------
    def _build_single(self) -> None:
        content = QWidget()
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 4, 4)
        v.setSpacing(9)
        self.image_box = ImageBox(self, radius=12, bg="#EFE7DB", placeholder="正在载入预览…", min_height=196)
        self.image_box.setFixedHeight(206)
        v.addWidget(self.image_box)
        self.missing_banner = QLabel("⚠  找不到这个文件，可能已被移动、改名或删除")
        self.missing_banner.setObjectName("errorBanner")
        self.missing_banner.setWordWrap(True)
        self.missing_banner.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.missing_banner.hide()
        v.addWidget(self.missing_banner)
        self.title_label = QLabel("")
        self.title_label.setObjectName("detailTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.title_label)
        self.sub_label = QLabel("")
        self.sub_label.setObjectName("mutedLabel")
        self.sub_label.setWordWrap(True)
        self.sub_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v.addWidget(self.sub_label)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.btn_view = QPushButton("查看大图")
        self.btn_open = QPushButton("打开")
        self.btn_reveal = QPushButton("定位")
        self.btn_relink = QPushButton("重新定位…")
        for btn in (self.btn_view, self.btn_open, self.btn_reveal, self.btn_relink):
            btn.setObjectName("smallButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view.setToolTip("打开全屏查看器（Enter）")
        self.btn_open.setToolTip("用系统默认程序打开原文件")
        self.btn_reveal.setToolTip("在资源管理器中显示")
        self.btn_relink.setToolTip("原文件被移动或改名后，手动重新选择它的新位置")
        self.btn_view.clicked.connect(self.openViewerRequested.emit)
        self.btn_open.clicked.connect(self.openFileRequested.emit)
        self.btn_reveal.clicked.connect(self.revealRequested.emit)
        self.btn_relink.clicked.connect(self.relinkRequested.emit)
        actions.addWidget(self.btn_view)
        actions.addWidget(self.btn_open)
        actions.addWidget(self.btn_reveal)
        actions.addWidget(self.btn_relink)
        actions.addStretch(1)
        v.addLayout(actions)

        rate_row = QHBoxLayout()
        rate_row.setSpacing(4)
        self.fav_btn = QToolButton()
        self.fav_btn.setObjectName("favButton")
        self.fav_btn.setCheckable(True)
        self.fav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fav_btn.setText("☆  收藏")
        self.fav_btn.setToolTip("收藏 / 取消收藏（F）")
        self.fav_btn.clicked.connect(lambda checked: self.favoriteToggled.emit(bool(checked)))
        rate_row.addWidget(self.fav_btn)
        rate_row.addStretch(1)
        self.stars = StarRating(self, star_size=20)
        self.stars.ratingClicked.connect(self._on_star_clicked)
        rate_row.addWidget(self.stars)
        v.addLayout(rate_row)

        # 标签
        head = QHBoxLayout()
        head.setContentsMargins(0, 2, 0, 0)
        lab = QLabel("标签")
        lab.setObjectName("sectionTitle")
        head.addWidget(lab)
        head.addStretch(1)
        self.btn_add_tag = QToolButton()
        self.btn_add_tag.setObjectName("miniButton")
        self.btn_add_tag.setText("＋")
        self.btn_add_tag.setToolTip("添加或移除标签")
        self.btn_add_tag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_tag.clicked.connect(self._show_tag_menu)
        head.addWidget(self.btn_add_tag)
        v.addLayout(head)
        self.tags_host = QWidget()
        self.tags_flow = FlowLayout(self.tags_host, h_spacing=6, v_spacing=6)
        v.addWidget(self.tags_host)

        # 收录书籍
        head2 = QHBoxLayout()
        head2.setContentsMargins(0, 2, 0, 0)
        lab2 = QLabel("收录书籍")
        lab2.setObjectName("sectionTitle")
        head2.addWidget(lab2)
        head2.addStretch(1)
        self.btn_add_album = QToolButton()
        self.btn_add_album.setObjectName("miniButton")
        self.btn_add_album.setText("＋")
        self.btn_add_album.setToolTip("把这张照片加入或移出一本书")
        self.btn_add_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_album.clicked.connect(self._show_album_menu)
        head2.addWidget(self.btn_add_album)
        v.addLayout(head2)
        self.albums_host = QWidget()
        self.albums_flow = FlowLayout(self.albums_host, h_spacing=6, v_spacing=6)
        v.addWidget(self.albums_host)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {theme.BORDER}; border: none;")
        v.addSpacing(2)
        v.addWidget(sep)
        v.addSpacing(2)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        grid.setColumnMinimumWidth(0, 58)
        grid.setColumnStretch(1, 1)
        rows = [
            ("taken", "拍摄时间"), ("camera", "相机"), ("lens", "镜头"),
            ("aperture", "光圈"), ("shutter", "快门"), ("iso", "ISO"),
            ("focal", "焦距"), ("dims", "分辨率"), ("format", "格式"), ("size", "文件大小"),
        ]
        self._meta_labels: dict[str, QLabel] = {}
        for idx, (key, caption) in enumerate(rows):
            k = QLabel(caption)
            k.setObjectName("metaKey")
            k.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            val = QLabel("—")
            val.setObjectName("metaValue")
            val.setWordWrap(True)
            # 长镜头名 / 长文件名不应把面板撑宽，始终在面板宽度内换行
            val.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(k, idx, 0)
            grid.addWidget(val, idx, 1)
            self._meta_labels[key] = val
        pk = QLabel("位置")
        pk.setObjectName("metaKey")
        pk.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._path_label = QLabel("—")
        self._path_label.setObjectName("metaPath")
        self._path_label.setWordWrap(True)
        self._path_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.addWidget(pk, len(rows), 0)
        grid.addWidget(self._path_label, len(rows), 1)
        v.addLayout(grid)
        v.addStretch(1)
        self.stack.addWidget(self._scroll(content))

    def _on_star_clicked(self, value: int) -> None:
        current = self._photo.rating if self._photo is not None else 0
        self.ratingChanged.emit(0 if value == current else value)

    def _show_tag_menu(self) -> None:
        if self._photo is None:
            return
        all_tags = self.repo.list_tags()
        current_ids = {t.id for t in self.repo.tags_for_photo(self._photo.id)}
        menu = QMenu(self)
        for tag in all_tags:
            act = menu.addAction(_dot_icon(tag.color), tag.name)
            act.setCheckable(True)
            act.setChecked(tag.id in current_ids)
            act.setData(tag.id)
        if not all_tags:
            empty = menu.addAction("还没有标签")
            empty.setEnabled(False)
        menu.addSeparator()
        new_act = menu.addAction("＋ 新建标签…")
        chosen = menu.exec(self.btn_add_tag.mapToGlobal(QPoint(-120, self.btn_add_tag.height() + 4)))
        if chosen is None:
            return
        if chosen is new_act:
            self.createTagRequested.emit()
        else:
            tag_id = chosen.data()
            if tag_id is not None:
                self.tagToggleRequested.emit(int(tag_id), bool(chosen.isChecked()))

    def _show_album_menu(self) -> None:
        if self._photo is None:
            return
        all_albums = self.repo.list_albums()
        current_ids = {a.id for a in self.repo.albums_for_photo(self._photo.id)}
        menu = QMenu(self)
        for album in all_albums:
            act = menu.addAction(album.name)
            act.setCheckable(True)
            act.setChecked(album.id in current_ids)
            act.setData(album.id)
        if not all_albums:
            empty = menu.addAction("还没有书籍")
            empty.setEnabled(False)
        menu.addSeparator()
        new_act = menu.addAction("＋ 新建书籍…")
        chosen = menu.exec(self.btn_add_album.mapToGlobal(QPoint(-120, self.btn_add_album.height() + 4)))
        if chosen is None:
            return
        if chosen is new_act:
            self.createAlbumRequested.emit()
        else:
            album_id = chosen.data()
            if album_id is not None:
                self.albumToggleRequested.emit(int(album_id), bool(chosen.isChecked()))

    def _fill_single(self, photo: Photo) -> None:
        self.title_label.setText(photo.filename)
        self.title_label.setToolTip(photo.path)
        kind = "RAW" if photo.is_raw else ("JPEG" if rules.format_kind(photo.ext) == "jpeg" else "图片")
        self.sub_label.setText(f"{kind}（{photo.ext.upper()}） · {rules.format_bytes(photo.size)}")
        self.missing_banner.setVisible(photo.missing)
        for btn in (self.btn_view, self.btn_open, self.btn_reveal):
            btn.setVisible(not photo.missing)
        self.btn_relink.setVisible(photo.missing)
        self.btn_view.setEnabled(not photo.missing)

        self.fav_btn.blockSignals(True)
        self.fav_btn.setChecked(photo.favorite)
        self.fav_btn.blockSignals(False)
        self.fav_btn.setText("★  已收藏" if photo.favorite else "☆  收藏")
        self.stars.set_rating(photo.rating)

        # 标签胶囊
        self.tags_flow.clear()
        tags = self.repo.tags_for_photo(photo.id)
        if tags:
            for tag in tags:
                chip = _chip(f"● {tag.name}", tag.color)
                chip.setToolTip(f"标签：{tag.name}")
                self.tags_flow.addWidget(chip)
        else:
            none = QLabel("暂无标签")
            none.setObjectName("mutedLabel")
            self.tags_flow.addWidget(none)
        self.tags_host.updateGeometry()

        # 书籍胶囊
        self.albums_flow.clear()
        albums = self.repo.albums_for_photo(photo.id)
        if albums:
            for album in albums:
                chip = _chip(f"▣ {album.name}", "#5F7D99", 24, 66)
                chip.setToolTip(f"收录书籍：《{album.name}》")
                self.albums_flow.addWidget(chip)
        else:
            none = QLabel("尚未收入任何书籍")
            none.setObjectName("mutedLabel")
            self.albums_flow.addWidget(none)
        self.albums_host.updateGeometry()

        m = self._meta_labels
        m["taken"].setText(photo.taken_at or "—")
        m["camera"].setText(rules.format_camera(photo.camera_make, photo.camera_model))
        m["lens"].setText(photo.lens or "—")
        m["aperture"].setText(rules.format_aperture(photo.aperture))
        m["shutter"].setText(photo.shutter or "—")
        m["iso"].setText(rules.format_iso(photo.iso))
        m["focal"].setText(rules.format_focal(photo.focal_length))
        m["dims"].setText(rules.format_dimensions(photo.width, photo.height))
        m["format"].setText(f"{kind}（{photo.ext.upper()}）")
        m["size"].setText(rules.format_bytes(photo.size))
        self._path_label.setText(photo.path)

        # 预览图
        if photo.missing:
            self.image_box.set_placeholder("原文件缺失")
        else:
            key = photo.thumb_key
            pm = self.provider.cached(key)
            if pm is not None:
                self.image_box.set_pixmap(pm)
            else:
                self.provider.request(photo)
                if self.provider.failed(key):
                    self.image_box.set_placeholder("无法载入预览")
                else:
                    self.image_box.set_placeholder("正在载入预览…")

    def _on_preview_ready(self, key: str) -> None:
        if self._book is not None:
            if key == self._book_key and self._book_resolved is not None:
                pm = self.provider.cached(key)
                if pm is not None:
                    self.book_cover.set_visual(self._book_resolved.visual(pm))
            return
        photo = self._photo
        if photo is None or key != self._photo_key or photo.missing:
            return
        pm = self.provider.cached(key)
        if pm is not None:
            self.image_box.set_pixmap(pm)
        elif self.provider.failed(key):
            self.image_box.set_placeholder("无法载入预览")

    # ---------- 多选摘要页 ----------
    def _build_multi(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 4, 4)
        v.setSpacing(8)
        self._multi_count = QLabel("0")
        self._multi_count.setObjectName("overviewBig")
        self._multi_count.setStyleSheet(f"color: {theme.ACCENT}; font-size: 36px; font-weight: 700;")
        v.addWidget(self._multi_count)
        cap = QLabel("张照片已选中")
        cap.setStyleSheet("font-size: 15px; font-weight: 600;")
        v.addWidget(cap)
        self._multi_detail = QLabel("")
        self._multi_detail.setObjectName("mutedLabel")
        self._multi_detail.setWordWrap(True)
        v.addWidget(self._multi_detail)
        v.addSpacing(8)
        tip = QLabel(
            "可以对选中的照片进行批量操作：\n"
            "· 收藏 / 取消收藏\n"
            "· 打星级评分\n"
            "· 添加标签\n"
            "· 加入书籍（你亲手分的类）\n"
            "· 从照片库移出（不会删除原文件）"
        )
        tip.setObjectName("tipLabel")
        tip.setWordWrap(True)
        v.addWidget(tip)
        v.addStretch(1)
        self.stack.addWidget(self._scroll(w))

    def _fill_multi(self, photos: list[Photo]) -> None:
        self._multi_count.setText(str(len(photos)))
        raw = sum(1 for p in photos if p.is_raw)
        jpeg = sum(1 for p in photos if rules.format_kind(p.ext) == "jpeg")
        other = len(photos) - raw - jpeg
        fav = sum(1 for p in photos if p.favorite)
        size = sum(p.size for p in photos)
        parts = []
        if raw:
            parts.append(f"RAW {raw} 张")
        if jpeg:
            parts.append(f"JPEG {jpeg} 张")
        if other:
            parts.append(f"其他 {other} 张")
        lines = [" · ".join(parts), f"合计 {rules.format_bytes(size)}" + (f" · 已收藏 {fav} 张" if fav else "")]
        self._multi_detail.setText("\n".join(lines))

    # ---------- 书籍详情页（书架视图中显示） ----------
    def _build_book(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 2, 4, 4)
        v.setSpacing(10)
        self.book_cover = BookCoverPreview(self, interactive=False, height=318)
        v.addWidget(self.book_cover)
        self.book_title = QLabel("")
        self.book_title.setObjectName("bookTitle")
        self.book_title.setWordWrap(True)
        v.addWidget(self.book_title)
        self.book_meta = QLabel("")
        self.book_meta.setObjectName("mutedLabel")
        self.book_meta.setWordWrap(True)
        v.addWidget(self.book_meta)
        self.book_cover_desc = QLabel("")
        self.book_cover_desc.setObjectName("mutedLabel")
        self.book_cover_desc.setWordWrap(True)
        v.addWidget(self.book_cover_desc)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.btn_edit_cover = QPushButton("✎  编辑封面…")
        self.btn_edit_cover.setObjectName("primaryButton")
        self.btn_edit_cover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit_cover.clicked.connect(lambda: self._emit_book_signal(self.editBookCoverRequested))
        row1.addWidget(self.btn_edit_cover, 1)
        self.btn_open_book = QPushButton("翻开这本书")
        self.btn_open_book.setObjectName("smallButton")
        self.btn_open_book.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_book.setToolTip("翻开这本书：读 Life Journey、写 Life Journey，或切到照片查看全部收藏（也可以双击书架上的书）")
        self.btn_open_book.clicked.connect(lambda: self._emit_book_signal(self.openBookRequested))
        row1.addWidget(self.btn_open_book)
        v.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.btn_rename_book = QPushButton("重命名…")
        self.btn_rename_book.setObjectName("smallButton")
        self.btn_rename_book.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rename_book.clicked.connect(lambda: self._emit_book_signal(self.renameBookRequested))
        row2.addWidget(self.btn_rename_book)
        self.btn_delete_book = QPushButton("删除这本书")
        self.btn_delete_book.setObjectName("dangerSmall")
        self.btn_delete_book.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete_book.clicked.connect(lambda: self._emit_delete_book())
        row2.addWidget(self.btn_delete_book)
        row2.addStretch(1)
        v.addLayout(row2)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {theme.BORDER}; border: none;")
        v.addSpacing(2)
        v.addWidget(sep)
        v.addSpacing(2)
        tip_title = QLabel("这本书可以怎么用")
        tip_title.setObjectName("sectionTitle")
        v.addWidget(tip_title)
        tip = QLabel(
            "· 翻开这本书，在「Life Journey」里写下带日期的文字，可以换多种字体，还能把照片插进句子之间。\n"
            "· 到「全部照片」选中照片，用顶部「加入书籍」收进这本书；照片仍留在照片库中，分类只由你决定。"
        )
        tip.setObjectName("tipLabel")
        tip.setWordWrap(True)
        tip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v.addWidget(tip)
        v.addStretch(1)
        self.stack.addWidget(self._scroll(w))

    def _emit_book_signal(self, sig) -> None:
        if self._book is not None:
            sig.emit(self._book.id)

    def _emit_delete_book(self) -> None:
        if self._book is not None:
            self.deleteBookRequested.emit(self._book.id)

    def set_book(self, album: Album | None) -> None:
        """书架视图：右侧显示一本书的封面、收录数量与操作。"""
        if album is None:
            self._book = None
            self._book_key = None
            self._book_resolved = None
            self._photos = []
            self._photo = None
            self._photo_key = None
            self.heading.setText("照片详情")
            self.stack.setCurrentIndex(0)
            return
        self._photos = []
        self._photo = None
        self._photo_key = None
        self._book = album
        self.heading.setText("书籍详情")
        resolved = resolve_book_cover(self.lib, album)
        self._book_resolved = resolved
        pm = None
        key = None
        if resolved.effective_mode in ("auto", "photo") and resolved.photo is not None:
            key = resolved.photo.thumb_key
            pm = self.provider.cached(key)
            if pm is None:
                self.provider.request(resolved.photo)
        elif resolved.effective_mode == "custom" and resolved.custom_path:
            candidate = QPixmap(resolved.custom_path)
            pm = candidate if not candidate.isNull() else None
        self._book_key = key
        self.book_cover.set_visual(resolved.visual(pm))
        self.book_title.setText(f"《{album.name}》")
        diary_count = self.lib.diary.count(album.id)
        if resolved.count or diary_count:
            meta = f"收录 {resolved.count} 张照片"
            if diary_count:
                meta += f" · {diary_count} 篇 Life Journey"
        else:
            meta = "空书 · 还没有收录照片或 Life Journey"
        self.book_meta.setText(meta)
        self.book_cover_desc.setText(f"封面：{resolved.description()}")
        self.book_cover_desc.setToolTip(resolved.description())
        self.stack.setCurrentIndex(3)

    # ---------- 对外 ----------
    def set_photos(self, photos: list[Photo]) -> None:
        self._book = None
        self._book_key = None
        self._book_resolved = None
        self.heading.setText("照片详情")
        self._photos = list(photos)
        if not photos:
            self._photo = None
            self._photo_key = None
            self.stack.setCurrentIndex(0)
            return
        if len(photos) > 1:
            self._photo = None
            self._photo_key = None
            self._fill_multi(photos)
            self.stack.setCurrentIndex(2)
            return
        photo = photos[0]
        self._photo = photo
        self._photo_key = photo.thumb_key
        self._fill_single(photo)
        self.stack.setCurrentIndex(1)

    def current_photo(self) -> Photo | None:
        return self._photo
