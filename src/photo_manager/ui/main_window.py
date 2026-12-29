"""主窗口：装配所有服务与界面，并处理交互流程。"""
from __future__ import annotations

import logging
import os
from typing import Any

from PySide6.QtCore import QPoint, QSize, QThreadPool, QTimer, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME, AppPaths
from ..domain import rules
from ..domain.models import Album, Photo, SearchQuery, Tag
from ..infra.files import normalize_path, open_with_default, reveal_in_explorer
from ..services.collections import Collections
from ..services.diary import DiaryService
from ..services.importer import Importer, ScanResult
from ..services.library import Library
from ..services.maintenance import Maintenance
from ..services.organizer import Organizer
from ..services.search import SORT_OPTIONS, SearchService
from . import theme
from .book_cover_dialog import BookCoverDialog
from .bookshelf import BookshelfView
from .detail_panel import DetailPanel
from .diary_editor import DiaryEditorDialog, DiaryImageStore
from .diary_view import DiaryView
from .font_registry import available_diary_fonts
from .dialogs import DuplicatesDialog, OrganizeDialog, SettingsDialog
from .grid_view import PhotoGrid
from .photo_model import PhotoListModel
from .sidebar import Sidebar, spec_key
from .viewer import PhotoViewer
from .widgets import EmptyState, GalleryPane
from .workers import ImageProvider, Task

log = logging.getLogger(__name__)

ALL_MEDIA_FILTER = (
    "照片文件 (*.jpg *.jpeg *.jpe *.jfif *.arw *.cr2 *.cr3 *.nef *.nrw *.dng *.orf *.rw2 "
    "*.raf *.pef *.srw *.sr2 *.srf *.raw *.rwl *.3fr *.erf *.kdc *.mrw *.x3f *.iiq "
    "*.png *.webp *.tif *.tiff *.bmp *.heic *.heif *.gif);;所有文件 (*.*)"
)


class MainWindow(QMainWindow):
    def __init__(self, paths: AppPaths | None = None):
        super().__init__()
        self.paths = (paths or AppPaths.default()).ensure()
        self.lib = Library.open(self.paths)
        self.importer = Importer(self.lib)
        self.collections = Collections(self.lib)
        self.diary = DiaryService(self.lib)
        self.search = SearchService(self.lib)
        self.maintenance = Maintenance(self.lib)
        self.organizer = Organizer(self.lib)

        self.setWindowTitle(f"{APP_NAME} · 照片管理")
        self.resize(1480, 920)
        self.setMinimumSize(1180, 720)
        self.nav_spec: dict[str, Any] = {"view": "all"}
        self._pending_shelf_select: int | None = None
        self._counts_cache: dict[str, int] = {}
        self._current_photos: list[Photo] = []
        self._scan_task: Task | None = None
        self._scan_keep: set[Task] = set()
        self._last_import_dir: str = ""
        self._suppress_selection = False

        self.thumbs = ImageProvider(self.paths, "thumb", self, max_workers=3, mem_limit=520)
        self.previews = ImageProvider(self.paths, "preview", self, max_workers=2, mem_limit=10)
        self.diary_images = DiaryImageStore(self.lib, self.previews)
        # 注册随软件附带的日记字体（下拉、正文与保存的 HTML 都使用真实字体族名）
        available_diary_fonts()

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(260)
        self._search_timer.timeout.connect(self._apply_search_filters)

        self._build_ui()
        self._connect_signals()
        self._refresh_all(preserve_selection=False, keep_scroll=False)

    # ==================================================================
    # 界面构建
    # ==================================================================
    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)

        # ---------- 顶栏 ----------
        top = QFrame()
        top.setObjectName("topBar")
        self.top_bar = top
        th = QHBoxLayout(top)
        th.setContentsMargins(20, 10, 20, 10)
        th.setSpacing(8)
        assets = theme.ensure_assets(self.paths.cache_dir / "ui")
        brand_mark = QLabel()
        brand_mark.setFixedSize(28, 28)
        brand_mark.setPixmap(theme.make_logo_pixmap(28, 2.0))
        th.addWidget(brand_mark)
        th.addSpacing(2)
        brand = QLabel("拾光")
        brand.setObjectName("brandTitle")
        th.addWidget(brand)
        brand_sub = QLabel("照片管理")
        brand_sub.setObjectName("brandSub")
        th.addWidget(brand_sub, 0, Qt.AlignmentFlag.AlignBottom)
        th.addSpacing(14)
        self.btn_import = QPushButton("＋  导入文件夹")
        self.btn_import.setObjectName("primaryButton")
        self.btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import.setToolTip("选择一个照片文件夹，原地建立索引（Ctrl+O）")
        th.addWidget(self.btn_import)
        self.btn_rescan = QPushButton("重新扫描")
        self.btn_rescan.setObjectName("ghostButton")
        self.btn_rescan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rescan.setToolTip("检查已导入文件夹中的新增、变更与缺失文件（F5）")
        th.addWidget(self.btn_rescan)
        th.addStretch(1)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchEdit")
        self.search_edit.setPlaceholderText("搜索文件名、相机、镜头…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(262)
        self.search_edit.setToolTip("输入关键词，多个词用空格分隔（Ctrl+F）")
        search_pm = QPixmap(str(assets / "search.png"))
        search_pm.setDevicePixelRatio(2.0)
        self.search_edit.addAction(QIcon(search_pm), QLineEdit.ActionPosition.LeadingPosition)
        th.addWidget(self.search_edit)
        self.format_combo = QComboBox()
        self.format_combo.addItem("全部格式", "")
        self.format_combo.addItem("RAW", "raw")
        self.format_combo.addItem("JPEG", "jpeg")
        self.format_combo.addItem("其他格式", "other")
        self.format_combo.setFixedWidth(128)
        self.format_combo.setToolTip("按文件格式筛选")
        th.addWidget(self.format_combo)
        self.sort_combo = QComboBox()
        for key, label in SORT_OPTIONS:
            self.sort_combo.addItem(label, key)
        self.sort_combo.setFixedWidth(190)
        self.sort_combo.setToolTip("排序方式")
        th.addWidget(self.sort_combo)
        self.btn_more = QToolButton()
        self.btn_more.setObjectName("moreButton")
        self.btn_more.setText("工具  ▾")
        self.btn_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more.setToolTip("更多工具：重复检测、整理照片、设置")
        self.btn_more.setMenu(self._build_tools_menu())
        th.addWidget(self.btn_more)
        root.addWidget(top)

        # ---------- 主体 ----------
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(0)
        splitter.setChildrenCollapsible(False)
        self.splitter = splitter

        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(208)
        self.sidebar.setMaximumWidth(270)
        splitter.addWidget(self.sidebar)

        center = GalleryPane()
        center.setObjectName("centerPane")
        cv = QVBoxLayout(center)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        header = QWidget()
        header.setObjectName("gridHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 14, 20, 8)
        hl.setSpacing(8)
        self.title_label = QLabel("全部照片")
        self.title_label.setObjectName("viewTitle")
        hl.addWidget(self.title_label)
        self.count_label = QLabel("")
        self.count_label.setObjectName("countLabel")
        hl.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        hl.addSpacing(8)

        self.batch_bar = QFrame()
        self.batch_bar.setObjectName("batchBar")
        bl = QHBoxLayout(self.batch_bar)
        bl.setContentsMargins(13, 5, 10, 5)
        bl.setSpacing(6)
        self.batch_label = QLabel("已选 0 张")
        self.batch_label.setObjectName("batchLabel")
        bl.addWidget(self.batch_label)
        bl.addSpacing(2)
        self.btn_batch_fav = self._batch_button("收藏", "收藏或取消收藏选中的照片（F）")
        self.btn_batch_rate = self._batch_button("评分 ▾", "给选中的照片打星级")
        self.btn_batch_tag = self._batch_button("加标签", "给选中的照片添加标签")
        self.btn_batch_album = self._batch_button("加入书籍", "把选中的照片收进你指定的书里")
        self.btn_batch_remove_album = self._batch_button("移出书籍", "把选中的照片从当前这本书中移出（照片仍留在照片库）")
        self.btn_batch_delete = self._batch_button("移出照片库", "只从照片库移除记录，不删除磁盘上的原文件", danger=True)
        for b in (self.btn_batch_fav, self.btn_batch_rate, self.btn_batch_tag, self.btn_batch_album,
                  self.btn_batch_remove_album, self.btn_batch_delete):
            bl.addWidget(b)
        self.batch_bar.setVisible(False)
        hl.addWidget(self.batch_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        # 书架视图专用的顶栏操作区
        self.shelf_bar = QWidget()
        sbl = QHBoxLayout(self.shelf_bar)
        sbl.setContentsMargins(0, 0, 0, 0)
        sbl.setSpacing(8)
        self.btn_new_book = QPushButton("＋  新建书籍")
        self.btn_new_book.setObjectName("primaryButton")
        self.btn_new_book.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_book.setToolTip("新建一本书，按你自己的想法给照片分类")
        sbl.addWidget(self.btn_new_book)
        self.shelf_bar.setVisible(False)
        hl.addWidget(self.shelf_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addStretch(1)
        cv.addWidget(header)

        # 书内二级导航：Life Journey / 照片（只在翻开一本书时出现）
        self.book_nav = QFrame()
        self.book_nav.setObjectName("bookNav")
        bnl = QHBoxLayout(self.book_nav)
        bnl.setContentsMargins(20, 0, 20, 8)
        bnl.setSpacing(6)
        self.btn_tab_diary = QPushButton("✎  Life Journey")
        self.btn_tab_photos = QPushButton("▦  照片")
        self.book_tabs_group = QButtonGroup(self)
        self.book_tabs_group.setExclusive(True)
        for idx, btn in enumerate((self.btn_tab_diary, self.btn_tab_photos)):
            btn.setObjectName("bookTabButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.book_tabs_group.addButton(btn, idx)
            bnl.addWidget(btn)
        self.btn_tab_diary.setToolTip("翻开这本书的 Life Journey 书页")
        self.btn_tab_photos.setToolTip("查看这本书收录的全部照片")
        bnl.addStretch(1)
        self.btn_new_entry = QPushButton("＋  新建 Life Journey")
        self.btn_new_entry.setObjectName("primaryButton")
        self.btn_new_entry.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_entry.setToolTip("为这本书写一篇新的 Life Journey，可插入不同字体和照片")
        bnl.addWidget(self.btn_new_entry)
        self.book_nav.setVisible(False)
        cv.addWidget(self.book_nav)

        self.center_stack = QStackedWidget()
        self.grid = PhotoGrid(self.thumbs)
        self.empty_state = EmptyState()
        self.bookshelf = BookshelfView(self.lib, self.thumbs)
        self.diary_view = DiaryView(self.lib, self.diary, self.diary_images)
        self.center_stack.addWidget(self.grid)
        self.center_stack.addWidget(self.empty_state)
        self.center_stack.addWidget(self.bookshelf)
        self.center_stack.addWidget(self.diary_view)
        cv.addWidget(self.center_stack, 1)
        splitter.addWidget(center)

        self.detail = DetailPanel(self.lib, self.previews)
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([232, 916, 336])
        root.addWidget(splitter, 1)

        # ---------- 状态栏 ----------
        status = QFrame()
        status.setObjectName("statusBar")
        sl = QHBoxLayout(status)
        sl.setContentsMargins(18, 5, 14, 5)
        sl.setSpacing(10)
        self.status_label = QLabel("就绪 · 双击照片可查看大图")
        self.status_label.setObjectName("statusLabel")
        sl.addWidget(self.status_label)
        sl.addStretch(1)
        self.task_label = QLabel("")
        self.task_label.setObjectName("statusTask")
        self.task_label.setMaximumWidth(380)
        self.task_label.setVisible(False)
        sl.addWidget(self.task_label)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(170)
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        sl.addWidget(self.progress)
        self.btn_task_cancel = QPushButton("取消")
        self.btn_task_cancel.setObjectName("smallButton")
        self.btn_task_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_task_cancel.setVisible(False)
        sl.addWidget(self.btn_task_cancel)
        root.addWidget(status)

    def _build_tools_menu(self) -> QMenu:
        menu = QMenu(self)
        act_dup = menu.addAction("查找重复照片…")
        act_dup.triggered.connect(self._open_duplicates)
        act_org = menu.addAction("整理照片…")
        act_org.triggered.connect(self._open_organizer)
        menu.addSeparator()
        act_settings = menu.addAction("设置与缓存…")
        act_settings.triggered.connect(self._open_settings)
        self._tools_menu = menu
        return menu

    @staticmethod
    def _batch_button(text: str, tooltip: str, danger: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("dangerSmall" if danger else "smallButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tooltip)
        return btn

    def _shortcut(self, key: str, slot, parent: QWidget | None = None,
                  context: Qt.ShortcutContext = Qt.ShortcutContext.WidgetWithChildrenShortcut) -> QShortcut:
        sc = QShortcut(QKeySequence(key), parent or self)
        sc.setContext(context)
        sc.activated.connect(slot)
        return sc

    # ==================================================================
    # 信号连接
    # ==================================================================
    def _connect_signals(self) -> None:
        self.btn_import.clicked.connect(self._on_import_clicked)
        self.btn_rescan.clicked.connect(self._on_rescan_clicked)
        self.sidebar.specActivated.connect(self._on_nav_spec)
        self.sidebar.actionRequested.connect(self._on_sidebar_action)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        self.search_edit.returnPressed.connect(self._apply_search_filters)
        self.format_combo.currentIndexChanged.connect(self._apply_search_filters)
        self.sort_combo.currentIndexChanged.connect(self._apply_search_filters)
        self.grid.selectionChanged.connect(self._on_selection_changed)
        self.grid.activated.connect(self._on_grid_activated)
        self.grid.customContextMenuRequested.connect(self._on_grid_context_menu)
        self.empty_state.actionClicked.connect(self._on_empty_action)
        self.btn_task_cancel.clicked.connect(self._on_scan_cancel)

        self.btn_batch_fav.clicked.connect(self._batch_toggle_favorite)
        self.btn_batch_rate.clicked.connect(self._batch_show_rating_menu)
        self.btn_batch_tag.clicked.connect(self._batch_add_tag)
        self.btn_batch_album.clicked.connect(self._batch_add_to_album)
        self.btn_batch_remove_album.clicked.connect(self._batch_remove_from_album)
        self.btn_batch_delete.clicked.connect(self._batch_remove_from_library)
        self.btn_new_book.clicked.connect(self._create_book_from_shelf)

        self.bookshelf.selectionChanged.connect(self._on_book_selected)
        self.bookshelf.openBookRequested.connect(self._open_book)
        self.bookshelf.editCoverRequested.connect(self._edit_book_cover)
        self.bookshelf.renameBookRequested.connect(self._rename_album)
        self.bookshelf.deleteBookRequested.connect(self._delete_album)
        self.bookshelf.newBookRequested.connect(self._create_book_from_shelf)
        self.btn_tab_diary.clicked.connect(lambda: self._switch_book_tab("diary"))
        self.btn_tab_photos.clicked.connect(lambda: self._switch_book_tab("photos"))
        self.btn_new_entry.clicked.connect(self._on_new_diary_entry)
        self.diary_view.newEntryRequested.connect(self._on_new_diary_entry)
        self.diary_view.editEntryRequested.connect(self._on_edit_diary_entry)
        self.diary_view.deleteEntryRequested.connect(self._on_delete_diary_entry)

        self.detail.openViewerRequested.connect(self._open_viewer_current)
        self.detail.openFileRequested.connect(self._open_current_file)
        self.detail.revealRequested.connect(self._reveal_current)
        self.detail.relinkRequested.connect(self._relink_current)
        self.detail.favoriteToggled.connect(self._detail_favorite)
        self.detail.ratingChanged.connect(self._detail_rating)
        self.detail.tagToggleRequested.connect(self._detail_tag_toggle)
        self.detail.createTagRequested.connect(self._detail_create_tag)
        self.detail.albumToggleRequested.connect(self._detail_album_toggle)
        self.detail.createAlbumRequested.connect(self._detail_create_album)
        self.detail.editBookCoverRequested.connect(self._edit_book_cover)
        self.detail.openBookRequested.connect(self._open_book)
        self.detail.renameBookRequested.connect(self._rename_album)
        self.detail.deleteBookRequested.connect(self._delete_album)

        # 仅在照片网格拥有焦点时生效的快捷键
        self._grid_shortcuts = [
            self._shortcut("F", self._grid_toggle_favorite, self.grid),
            self._shortcut("Delete", self._batch_remove_from_library, self.grid),
            self._shortcut("Escape", self.grid.clearSelection, self.grid),
        ]
        for i in range(6):
            self._grid_shortcuts.append(
                self._shortcut(str(i), lambda r=i: self._grid_set_rating(r), self.grid)
            )
        # 全局快捷键
        self._sc_import = self._shortcut("Ctrl+O", self._on_import_clicked, self, Qt.ShortcutContext.ApplicationShortcut)
        self._sc_rescan = self._shortcut("F5", self._on_rescan_clicked, self, Qt.ShortcutContext.ApplicationShortcut)
        self._sc_find = self._shortcut("Ctrl+F", self._focus_search, self, Qt.ShortcutContext.ApplicationShortcut)

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    # ==================================================================
    # 查询与刷新
    # ==================================================================
    def _query(self) -> SearchQuery:
        spec = self.nav_spec
        q = SearchQuery(view=str(spec.get("view", "all")))
        if q.view == "timeline":
            year = spec.get("year")
            month = spec.get("month")
            q.year = int(year) if year is not None else None
            q.month = int(month) if month is not None else None
        elif q.view == "album":
            q.album_id = spec.get("album_id")
        elif q.view == "tag":
            q.tag_id = spec.get("tag_id")
        q.text = self.search_edit.text().strip()
        q.format = str(self.format_combo.currentData() or "")
        q.sort = str(self.sort_combo.currentData() or "taken_desc")
        return q

    def _validate_nav_spec(self) -> None:
        spec = self.nav_spec
        if spec.get("view") == "album" and self.lib.collections_repo.get_album(spec.get("album_id")) is None:
            self.nav_spec = {"view": "all"}
        elif spec.get("view") == "tag" and self.lib.collections_repo.get_tag(spec.get("tag_id")) is None:
            self.nav_spec = {"view": "all"}

    def _refresh_sidebar(self) -> None:
        self._validate_nav_spec()
        self._counts_cache = self.search.counts()
        timeline = self.search.timeline_counts()
        albums = self.search.albums()
        tags = self.search.tags()
        self.sidebar.rebuild(self._counts_cache, timeline, albums, tags, spec_key(self.nav_spec))
        self.detail.set_overview(self._counts_cache, [s.path for s in self.lib.sources.list_all()])

    def _refresh_all(self, preserve_selection: bool = True, keep_scroll: bool = True) -> None:
        self._refresh_sidebar()
        self._reload_photos(preserve_selection=preserve_selection, keep_scroll=keep_scroll)

    def _reload_photos(self, preserve_selection: bool = True, keep_scroll: bool = False,
                       selected_ids: list[int] | None = None) -> None:
        if self.nav_spec.get("view") == "bookshelf":
            self._show_bookshelf()
            return
        if self._is_book_diary_view():
            self._show_book_diary()
            return
        self._enter_photo_mode_ui()
        if self.nav_spec.get("view") == "album":
            album = self.lib.collections_repo.get_album(self.nav_spec.get("album_id"))
            if album is not None:
                self._show_book_nav("photos", album)
            else:
                self.book_nav.setVisible(False)
        else:
            self.book_nav.setVisible(False)
        if selected_ids is None:
            selected_ids = self.grid.selected_ids() if preserve_selection else []
        q = self._query()
        try:
            photos = self.search.search(q)
        except Exception:
            log.exception("查询照片失败")
            photos = []
        self._current_photos = photos
        self.grid.set_photos(photos, keep_scroll=keep_scroll)
        self.title_label.setText(self.search.title_for(q))
        self.count_label.setText(f"共 {len(photos):,} 张")

        if photos:
            self.center_stack.setCurrentIndex(0)
        else:
            total = self._counts_cache.get("all", 0)
            missing = self._counts_cache.get("missing", 0)
            if total == 0 and missing == 0:
                self.empty_state.set_state(
                    "welcome",
                    "把相机里的好照片，\n收进拾光",
                    "导入一个照片文件夹，拾光会在原地为照片建立索引。\n"
                    "支持相机 RAW（ARW / CR2 / CR3 / NEF / DNG / RAF 等）与 JPEG，\n"
                    "不会复制、修改或删除你的原文件。",
                    "选择文件夹导入",
                    "照片保留在原位置 · RAW 与 JPEG 可混排浏览",
                )
            elif total == 0 and missing > 0:
                self.empty_state.set_state(
                    "filtered",
                    "照片都暂时找不到了",
                    f"照片库中有 {missing} 张照片，但磁盘上的原文件已被移动、改名或删除。\n"
                    "请重新连接移动硬盘，或在“缺失文件”里重新定位后重新扫描。",
                    "重新扫描",
                    "",
                )
            elif self.nav_spec.get("view") == "album":
                album = self.lib.collections_repo.get_album(self.nav_spec.get("album_id"))
                book_name = album.name if album is not None else "这本书"
                self.empty_state.set_state(
                    "filtered",
                    f"《{book_name}》里还没有照片",
                    "到「全部照片」里选中想和它放在一起的照片，再点顶部的「加入书籍」收进来。\n"
                    "这本书怎么分、放什么，全由你自己决定。",
                    "去全部照片",
                    "",
                )
            else:
                self.empty_state.set_state(
                    "filtered",
                    "没有符合条件的照片",
                    "换个搜索关键词、放宽格式筛选，或到左侧选择其他书籍、标签与时间。",
                    "清除筛选",
                    "",
                )
            self.center_stack.setCurrentIndex(1)
        if selected_ids:
            self.grid.select_ids(selected_ids)
        else:
            self._on_selection_changed()

    def _after_mutation(self, message: str | None = None) -> None:
        if message:
            self._set_status(message)
        self._refresh_all(preserve_selection=True, keep_scroll=True)

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setToolTip(message)

    # ==================================================================
    # 我的书架
    # ==================================================================
    def _enter_photo_mode_ui(self) -> None:
        self.search_edit.setEnabled(True)
        self.format_combo.setEnabled(True)
        self.sort_combo.setEnabled(True)
        self.shelf_bar.setVisible(False)

    def _is_book_diary_view(self) -> bool:
        return (
            self.nav_spec.get("view") == "album"
            and self.nav_spec.get("tab", "diary") == "diary"
        )

    def _current_book(self) -> Album | None:
        if self.nav_spec.get("view") != "album":
            return None
        return self.lib.collections_repo.get_album(self.nav_spec.get("album_id"))

    def _show_book_nav(self, mode: str, album: Album) -> None:
        """书内二级导航：Life Journey / 照片 与「新建 Life Journey」按钮。"""
        diary_count = self.diary.entry_count(album.id)
        self.book_nav.setVisible(True)
        for btn, checked in ((self.btn_tab_diary, mode == "diary"), (self.btn_tab_photos, mode == "photos")):
            btn.blockSignals(True)
            btn.setChecked(checked)
            btn.blockSignals(False)
        self.btn_tab_diary.setText(f"✎  Life Journey {diary_count}")
        self.btn_tab_photos.setText(f"▦  照片 {album.count}")
        self.btn_new_entry.setVisible(mode == "diary")

    def _switch_book_tab(self, which: str) -> None:
        if self.nav_spec.get("view") != "album":
            return
        self.nav_spec["tab"] = "diary" if which == "diary" else "photos"
        self._reload_photos(preserve_selection=False, keep_scroll=False)

    def _show_book_diary(self, preserve_scroll: bool = False) -> None:
        album = self._current_book()
        if album is None:
            self.nav_spec = {"view": "all"}
            self._reload_photos(preserve_selection=False, keep_scroll=False)
            return
        self._current_photos = []
        self.batch_bar.setVisible(False)
        self.search_edit.setEnabled(False)
        self.format_combo.setEnabled(False)
        self.sort_combo.setEnabled(False)
        self.shelf_bar.setVisible(False)
        self._show_book_nav("diary", album)
        diary_count = self.diary.entry_count(album.id)
        self.title_label.setText(f"《{album.name}》")
        self.count_label.setText(f"{diary_count} 篇 Life Journey · 收录 {album.count} 张照片")
        self.center_stack.setCurrentIndex(3)
        self.diary_view.set_book(album, keep_scroll=preserve_scroll)
        self.detail.set_book(album)

    def _refresh_after_diary_change(self, keep_scroll: bool = False) -> None:
        album = self._current_book()
        if album is None or not self._is_book_diary_view():
            return
        self._refresh_sidebar()
        fresh = self.lib.collections_repo.get_album(album.id)
        if fresh is None:
            self.nav_spec = {"view": "all"}
            self._refresh_all(preserve_selection=False, keep_scroll=False)
            return
        self._show_book_diary(preserve_scroll=keep_scroll)

    def _on_new_diary_entry(self) -> None:
        album = self._current_book()
        if album is None:
            return
        dlg = DiaryEditorDialog(
            self.lib, self.diary, self.diary_images, self.thumbs, album, None, self
        )
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        saved = dlg.saved_entry
        dlg.deleteLater()
        if not accepted or saved is None:
            return
        self._set_status(f"已保存《{album.name}》的 Life Journey：{self.diary.display_title(saved)}")
        self._refresh_after_diary_change(keep_scroll=False)

    def _on_edit_diary_entry(self, entry_id: int) -> None:
        album = self._current_book()
        entry = self.diary.get_entry(entry_id)
        if album is None or entry is None:
            return
        dlg = DiaryEditorDialog(
            self.lib, self.diary, self.diary_images, self.thumbs, album, entry, self
        )
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        saved = dlg.saved_entry
        dlg.deleteLater()
        if not accepted or saved is None:
            return
        self._set_status(f"已更新 Life Journey：{self.diary.display_title(saved)}")
        self._refresh_after_diary_change(keep_scroll=True)

    def _on_delete_diary_entry(self, entry_id: int) -> None:
        entry = self.diary.get_entry(entry_id)
        if entry is None:
            return
        title = self.diary.display_title(entry)
        answer = QMessageBox.question(
            self, "删除这篇 Life Journey",
            f"确定删除 Life Journey《{title}》（{entry.entry_date}）吗？\n\n"
            "只删除这一篇的文字和照片引用；照片仍然留在照片库和这本书里，其他 Life Journey 不受影响。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.diary.delete_entry(entry_id)
        self._set_status(f"已删除 Life Journey《{title}》（照片仍在）")
        self._refresh_after_diary_change(keep_scroll=True)

    def _show_bookshelf(self, select_id: int | None = None) -> None:
        self._current_photos = []
        self.batch_bar.setVisible(False)
        self.book_nav.setVisible(False)
        self.search_edit.setEnabled(False)
        self.format_combo.setEnabled(False)
        self.sort_combo.setEnabled(False)
        self.shelf_bar.setVisible(True)
        albums = self.search.albums()
        total_photos = sum(a.count for a in albums)
        self.title_label.setText("我的书架")
        self.count_label.setText(f"{len(albums)} 本 · 共收录 {total_photos} 张照片")
        self.center_stack.setCurrentIndex(2)
        pending = select_id if select_id is not None else self._pending_shelf_select
        self._pending_shelf_select = None
        self.bookshelf.set_books(albums, select_id=pending)

    def _on_book_selected(self, album_id: int) -> None:
        if album_id is None or album_id < 0:
            self.detail.set_book(None)
            return
        album = self.lib.collections_repo.get_album(album_id)
        self.detail.set_book(album)

    def _create_book_from_shelf(self) -> None:
        self._create_album_interactive()

    def _open_book(self, album_id: int) -> None:
        album = self.lib.collections_repo.get_album(album_id)
        if album is None:
            return
        # 打开整本书：清空搜索/格式筛选，让书里的照片全部显示
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.format_combo.blockSignals(True)
        self.format_combo.setCurrentIndex(0)
        self.format_combo.blockSignals(False)
        self._search_timer.stop()
        self.nav_spec = {"view": "album", "album_id": album_id}
        self.nav_spec["tab"] = "diary"
        self._refresh_all(preserve_selection=False, keep_scroll=False)
        self._set_status(f"已翻开《{album.name}》 · 在「Life Journey」里写点文字，或切到「照片」看全部照片")

    def _edit_book_cover(self, album_id: int) -> None:
        album = self.lib.collections_repo.get_album(album_id)
        if album is None:
            return
        dialog = BookCoverDialog(self.lib, self.collections, self.thumbs, self.previews, album, self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted:
            return
        updated = dialog.saved_album or album
        message = f"已更新《{updated.name}》的封面"
        if self.nav_spec.get("view") == "bookshelf":
            self._set_status(message)
            self._show_bookshelf(select_id=updated.id)
        else:
            self._after_mutation(message)

    # ==================================================================
    # 选择与详情联动
    # ==================================================================
    def _on_selection_changed(self) -> None:
        if self._suppress_selection:
            return
        if self.nav_spec.get("view") == "bookshelf" or self._is_book_diary_view():
            self.batch_bar.setVisible(False)
            return
        photos = self.grid.selected_photos()
        n = len(photos)
        self.batch_bar.setVisible(n > 0)
        if n > 0:
            self.batch_label.setText(f"已选 {n} 张")
            all_fav = all(p.favorite for p in photos)
            self.btn_batch_fav.setText("取消收藏" if all_fav else "收藏")
            self.btn_batch_remove_album.setVisible(self.nav_spec.get("view") == "album")
        self.detail.set_photos(photos)

    def _selected_photos(self) -> list[Photo]:
        return self.grid.selected_photos()

    def _selected_ids(self) -> list[int]:
        return [p.id for p in self._selected_photos()]

    # ==================================================================
    # 左侧导航
    # ==================================================================
    def _on_nav_spec(self, spec: dict[str, Any]) -> None:
        self.nav_spec = dict(spec)
        if self.nav_spec.get("view") == "album" and not self.nav_spec.get("tab"):
            self.nav_spec["tab"] = "diary"
        self._reload_photos(preserve_selection=False, keep_scroll=False)

    def _on_sidebar_action(self, action: str, payload: Any) -> None:
        if action == "new_album":
            self._create_album_interactive()
        elif action == "new_tag":
            self._create_tag_interactive()
        elif action == "rename_album":
            self._rename_album(int(payload))
        elif action == "edit_cover_album":
            self._edit_book_cover(int(payload))
        elif action == "delete_album":
            self._delete_album(int(payload))
        elif action == "rename_tag":
            self._rename_tag(int(payload))
        elif action == "delete_tag":
            self._delete_tag(int(payload))

    def _prompt_text(self, title: str, label: str, text: str = "") -> str | None:
        value, ok = QInputDialog.getText(self, title, label, QLineEdit.EchoMode.Normal, text)
        if not ok:
            return None
        value = value.strip()
        if not value:
            return None
        return value

    def _create_album_interactive(self, add_photo_ids: list[int] | None = None) -> Album | None:
        name = self._prompt_text("新建书籍", "给这本书起个名字：")
        if name is None:
            return None
        try:
            album = self.collections.create_album(name)
        except ValueError as exc:
            QMessageBox.warning(self, "无法创建书籍", str(exc))
            return None
        if add_photo_ids:
            self.collections.add_to_album(album.id, add_photo_ids)
            message = f"已创建书籍《{album.name}》，并收入 {len(add_photo_ids)} 张照片"
        else:
            message = f"已在书架上新建《{album.name}》，现在可以编辑封面"
        if self.nav_spec.get("view") == "bookshelf":
            self._pending_shelf_select = album.id
        self._after_mutation(message)
        return album

    def _create_tag_interactive(self, add_photo_ids: list[int] | None = None) -> Tag | None:
        name = self._prompt_text("新建标签", "标签名称：")
        if name is None:
            return None
        try:
            tag = self.collections.create_tag(name)
        except ValueError as exc:
            QMessageBox.warning(self, "无法创建标签", str(exc))
            return None
        if add_photo_ids:
            self.collections.add_tags(add_photo_ids, [tag.id])
            self._after_mutation(f"已创建标签“{tag.name}”，并添加到 {len(add_photo_ids)} 张照片")
        else:
            self._after_mutation(f"已创建标签“{tag.name}”")
        return tag

    def _rename_album(self, album_id: int) -> None:
        album = self.lib.collections_repo.get_album(album_id)
        if album is None:
            return
        name = self._prompt_text("重命名书籍", "新的书名：", album.name)
        if name is None or name == album.name:
            return
        try:
            self.collections.rename_album(album_id, name)
        except ValueError as exc:
            QMessageBox.warning(self, "无法重命名", str(exc))
            return
        self._after_mutation(f"书籍已改名为《{name}》")

    def _delete_album(self, album_id: int) -> None:
        album = self.lib.collections_repo.get_album(album_id)
        if album is None:
            return
        answer = QMessageBox.question(
            self, "删除书籍",
            f"确定删除《{album.name}》这本书吗？\n\n书里的照片仍保留在照片库中，不会被移出照片库；只删除这本书和它的封面。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.collections.delete_album(album_id)
        if self.nav_spec.get("view") == "album" and self.nav_spec.get("album_id") == album_id:
            self.nav_spec = {"view": "all"}
        self._after_mutation(f"已删除书籍《{album.name}》（照片仍在照片库中）")

    def _rename_tag(self, tag_id: int) -> None:
        tag = self.lib.collections_repo.get_tag(tag_id)
        if tag is None:
            return
        name = self._prompt_text("重命名标签", "新的标签名称：", tag.name)
        if name is None or name == tag.name:
            return
        try:
            self.collections.rename_tag(tag_id, name)
        except ValueError as exc:
            QMessageBox.warning(self, "无法重命名", str(exc))
            return
        self._after_mutation(f"标签已重命名为“{name}”")

    def _delete_tag(self, tag_id: int) -> None:
        tag = self.lib.collections_repo.get_tag(tag_id)
        if tag is None:
            return
        answer = QMessageBox.question(
            self, "删除标签",
            f"确定删除标签“{tag.name}”吗？\n\n照片本身不会受影响，只是这些照片不再带有该标签。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.collections.delete_tag(tag_id)
        if self.nav_spec.get("view") == "tag" and self.nav_spec.get("tag_id") == tag_id:
            self.nav_spec = {"view": "all"}
        self._after_mutation(f"已删除标签“{tag.name}”")

    # ==================================================================
    # 搜索
    # ==================================================================
    def _on_search_text_changed(self, text: str) -> None:
        self._search_timer.start()

    def _apply_search_filters(self, *args) -> None:
        self._search_timer.stop()
        self._reload_photos(preserve_selection=False, keep_scroll=False)

    def _on_empty_action(self) -> None:
        if self.empty_state.mode == "welcome":
            self._on_import_clicked()
            return
        if self._counts_cache.get("all", 0) == 0 and self._counts_cache.get("missing", 0) > 0:
            self._on_rescan_clicked()
            return
        self._clear_filters()

    def _clear_filters(self) -> None:
        self._suppress_selection = True
        self.search_edit.blockSignals(True)
        self.format_combo.blockSignals(True)
        self.search_edit.clear()
        self.format_combo.setCurrentIndex(0)
        self.search_edit.blockSignals(False)
        self.format_combo.blockSignals(False)
        self._suppress_selection = False
        self._search_timer.stop()
        self.nav_spec = {"view": "all"}
        self._refresh_all(preserve_selection=False, keep_scroll=False)

    # ==================================================================
    # 导入 / 扫描
    # ==================================================================
    def _on_import_clicked(self) -> None:
        if self._scan_task is not None:
            self._set_status("正在扫描中，请稍候…")
            return
        start = self._last_import_dir
        if not start:
            pictures = os.path.join(os.path.expanduser("~"), "Pictures")
            start = pictures if os.path.isdir(pictures) else os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "选择要导入的照片文件夹", start)
        if not folder:
            return
        folder = normalize_path(folder)
        self._last_import_dir = folder
        try:
            source, created = self.importer.register_folder(folder)
        except ValueError as exc:
            QMessageBox.warning(self, "无法导入", str(exc))
            return
        if not created:
            self._set_status(f"该文件夹已在照片库中，将重新扫描：{source.path}")
        self._launch_scan([source.id], rescan_all=False)

    def _on_rescan_clicked(self) -> None:
        if self._scan_task is not None:
            self._set_status("正在扫描中，请稍候…")
            return
        sources = self.lib.sources.list_all()
        if not sources:
            self._set_status("还没有导入任何文件夹")
            return
        self._launch_scan(None, rescan_all=True)

    def _launch_scan(self, source_ids: list[int] | None, rescan_all: bool) -> None:
        if self._scan_task is not None:
            return

        def work(task: Task) -> ScanResult:
            if rescan_all:
                return self.importer.scan_all(
                    progress=lambda c, t, label: task.report(c, t, label),
                    cancel=lambda: task.is_cancelled(),
                )
            result = ScanResult()
            for sid in source_ids or []:
                if task.is_cancelled():
                    result.cancelled = True
                    break
                r = self.importer.scan_source(
                    sid,
                    progress=lambda c, t, label: task.report(c, t, label),
                    cancel=lambda: task.is_cancelled(),
                )
                result.merge(r)
                if r.cancelled:
                    break
            return result

        task = Task(work, "scan")
        self._scan_task = task
        self._scan_keep.add(task)
        task.signals.progress.connect(self._on_scan_progress)
        task.signals.finished.connect(self._on_scan_finished)
        task.signals.failed.connect(self._on_scan_failed)
        self._set_scanning_ui(True)
        self._set_status("正在扫描照片…")
        QThreadPool.globalInstance().start(task)

    def _set_scanning_ui(self, active: bool) -> None:
        self.btn_import.setEnabled(not active)
        self.btn_rescan.setEnabled(not active)
        self.progress.setVisible(active)
        self.task_label.setVisible(active)
        self.btn_task_cancel.setVisible(active)
        self.btn_task_cancel.setEnabled(True)
        if active:
            self.progress.setRange(0, 0)
            self.task_label.setText("准备扫描…")
        else:
            self.task_label.setText("")
            self.btn_task_cancel.setText("取消")

    def _on_scan_progress(self, cur: int, total: int, label: str) -> None:
        if total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(cur)
            text = f"{label}  {cur}/{total}" if label else f"{cur}/{total}"
        else:
            self.progress.setRange(0, 0)
            text = label or "正在扫描…"
        fm = self.task_label.fontMetrics()
        self.task_label.setText(fm.elidedText(text, Qt.TextElideMode.ElideMiddle, 370))
        self.task_label.setToolTip(text)

    def _on_scan_cancel(self) -> None:
        if self._scan_task is not None:
            self._scan_task.cancel()
            self.task_label.setText("正在停止扫描…")
            self.btn_task_cancel.setEnabled(False)

    def _on_scan_finished(self, result: Any) -> None:
        task = self._scan_task
        self._scan_task = None
        if task is not None:
            self._scan_keep.discard(task)
        self._set_scanning_ui(False)
        summary = result.summary() if hasattr(result, "summary") else "扫描完成"
        self._refresh_all(preserve_selection=True, keep_scroll=True)
        self._set_status("扫描完成：" + summary if not getattr(result, "cancelled", False) else "扫描已取消：" + summary)
        errors = getattr(result, "errors", [])
        if errors:
            lines = [f"· {os.path.basename(p)}：{e}" for p, e in errors[:10]]
            if len(errors) > 10:
                lines.append(f"… 以及另外 {len(errors) - 10} 个文件")
            QMessageBox.warning(self, "部分文件未能导入", "\n".join(lines))

    def _on_scan_failed(self, message: str) -> None:
        task = self._scan_task
        self._scan_task = None
        if task is not None:
            self._scan_keep.discard(task)
        self._set_scanning_ui(False)
        self._set_status("扫描失败")
        QMessageBox.warning(self, "扫描失败", f"扫描照片时出错：\n{message}")

    # ==================================================================
    # 批量操作
    # ==================================================================
    def _batch_toggle_favorite(self) -> None:
        photos = self._selected_photos()
        if not photos:
            return
        new_value = not all(p.favorite for p in photos)
        ids = [p.id for p in photos]
        self.collections.set_favorite(ids, new_value)
        self._after_mutation(
            f"已收藏 {len(ids)} 张照片" if new_value else f"已取消收藏 {len(ids)} 张照片"
        )

    def _batch_set_rating(self, rating: int) -> None:
        photos = self._selected_photos()
        if not photos:
            return
        ids = [p.id for p in photos]
        self.collections.set_rating(ids, rating)
        self._after_mutation(
            f"已将 {len(ids)} 张照片评为 {rating} 星" if rating else f"已清除 {len(ids)} 张照片的评分"
        )

    def _batch_show_rating_menu(self) -> None:
        if not self._selected_photos():
            return
        menu = QMenu(self)
        none_act = menu.addAction("清除评分")
        mapping: dict[Any, int] = {none_act: 0}
        for i in range(1, 6):
            act = menu.addAction("★" * i + f"   {i} 星")
            mapping[act] = i
        chosen = menu.exec(self.btn_batch_rate.mapToGlobal(QPoint(0, self.btn_batch_rate.height() + 4)))
        if chosen is not None and chosen in mapping:
            self._batch_set_rating(mapping[chosen])

    def _batch_add_tag(self) -> None:
        photos = self._selected_photos()
        if not photos:
            return
        tags = self.search.tags()
        new_label = "＋ 新建标签…"
        items = [t.name for t in tags] + [new_label]
        choice, ok = QInputDialog.getItem(self, "添加标签", "选择要添加的标签：", items, 0, False)
        if not ok or not choice:
            return
        ids = [p.id for p in photos]
        if choice == new_label:
            self._create_tag_interactive(ids)
            return
        tag = next((t for t in tags if t.name == choice), None)
        if tag is None:
            return
        added = self.collections.add_tags(ids, [tag.id])
        self._after_mutation(
            f"已为 {len(ids)} 张照片添加标签“{tag.name}”" + (f"（其中 {added} 张新增）" if added != len(ids) else "")
        )

    def _batch_add_to_album(self) -> None:
        photos = self._selected_photos()
        if not photos:
            return
        albums = self.search.albums()
        new_label = "＋ 新建书籍…"
        items = [a.name for a in albums] + [new_label]
        choice, ok = QInputDialog.getItem(self, "加入书籍", "把选中的照片收进哪本书？", items, 0, False)
        if not ok or not choice:
            return
        ids = [p.id for p in photos]
        if choice == new_label:
            self._create_album_interactive(ids)
            return
        album = next((a for a in albums if a.name == choice), None)
        if album is None:
            return
        added = self.collections.add_to_album(album.id, ids)
        self._after_mutation(f"已把 {len(ids)} 张照片收进《{album.name}》" + (f"（{added} 张为新收进）" if added != len(ids) else ""))

    def _batch_remove_from_album(self) -> None:
        if self.nav_spec.get("view") != "album":
            return
        album_id = self.nav_spec.get("album_id")
        photos = self._selected_photos()
        if not photos or album_id is None:
            return
        removed = self.collections.remove_from_album(int(album_id), [p.id for p in photos])
        self._after_mutation(f"已从这本书移出 {removed} 张照片（照片仍在照片库中）")

    def _batch_remove_from_library(self) -> None:
        photos = self._selected_photos()
        if not photos:
            return
        ids = [p.id for p in photos]
        answer = QMessageBox.question(
            self, "移出照片库",
            f"确定将选中的 {len(ids)} 张照片移出照片库吗？\n\n"
            "· 仅移除照片库中的记录、收藏、评分、标签与书籍收录关系\n"
            "· 磁盘上的原始文件不会被删除，也不会被修改\n"
            "· 以后可再次导入所在文件夹",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = self.maintenance.remove_from_library(ids)
        self._after_mutation(f"已从照片库移出 {removed} 张照片（原文件仍保留在磁盘上）")

    # ==================================================================
    # 网格快捷键与菜单
    # ==================================================================
    def _grid_toggle_favorite(self) -> None:
        self._batch_toggle_favorite()

    def _grid_set_rating(self, rating: int) -> None:
        self._batch_set_rating(rating)

    def _on_grid_activated(self, index) -> None:
        photo = index.data(PhotoListModel.PhotoRole) if index.isValid() else None
        if not isinstance(photo, Photo):
            return
        self._open_viewer(photo.id)

    def _on_grid_context_menu(self, pos: QPoint) -> None:
        index = self.grid.indexAt(pos)
        photo = self.grid.photo_at(index.row()) if index.isValid() else None
        if photo is None:
            return
        if photo.id not in self.grid.selected_ids():
            self.grid.select_ids([photo.id])
        selected = self._selected_photos()
        ids = [p.id for p in selected]
        menu = QMenu(self)
        act_open = menu.addAction("查看大图")
        act_open.setEnabled(not photo.missing)
        act_open_file = menu.addAction("用默认程序打开")
        act_open_file.setEnabled(not photo.missing)
        act_reveal = menu.addAction("在资源管理器中显示")
        act_relink = menu.addAction("重新定位…") if photo.missing else None
        menu.addSeparator()
        all_fav = all(p.favorite for p in selected)
        act_fav = menu.addAction("取消收藏（F）" if all_fav else "收藏（F）")
        rate_menu = menu.addMenu("评分")
        rate_map: dict[Any, int] = {}
        none_act = rate_menu.addAction("清除评分")
        rate_map[none_act] = 0
        for i in range(1, 6):
            a = rate_menu.addAction("★" * i + f"   {i} 星")
            rate_map[a] = i
        act_tag = menu.addAction("添加标签…")
        act_album = menu.addAction("加入书籍…")
        act_remove_album = menu.addAction("移出当前书籍") if self.nav_spec.get("view") == "album" else None
        menu.addSeparator()
        act_delete = menu.addAction("从照片库移出（Del）")
        chosen = menu.exec(self.grid.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_open:
            self._open_viewer(photo.id)
        elif chosen is act_open_file:
            open_with_default(photo.path)
        elif chosen is act_reveal:
            reveal_in_explorer(photo.path)
        elif act_relink is not None and chosen is act_relink:
            self._relink_photo(photo)
        elif chosen is act_fav:
            new_value = not all_fav
            self.collections.set_favorite(ids, new_value)
            self._after_mutation(f"已收藏 {len(ids)} 张照片" if new_value else f"已取消收藏 {len(ids)} 张照片")
        elif chosen in rate_map:
            self._batch_set_rating(rate_map[chosen])
        elif chosen is act_tag:
            self._batch_add_tag()
        elif chosen is act_album:
            self._batch_add_to_album()
        elif act_remove_album is not None and chosen is act_remove_album:
            self._batch_remove_from_album()
        elif chosen is act_delete:
            self._batch_remove_from_library()

    # ==================================================================
    # 单张详情操作
    # ==================================================================
    def _single_photo(self) -> Photo | None:
        return self.detail.current_photo()

    def _detail_favorite(self, value: bool) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        self.collections.set_favorite([photo.id], value)
        self._after_mutation("已收藏" if value else "已取消收藏")

    def _detail_rating(self, rating: int) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        self.collections.set_rating([photo.id], rating)
        self._after_mutation(f"已评为 {rating} 星" if rating else "已清除评分")

    def _detail_tag_toggle(self, tag_id: int, add: bool) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        name = ""
        tag = self.lib.collections_repo.get_tag(tag_id)
        if tag is not None:
            name = tag.name
        if add:
            self.collections.add_tags([photo.id], [tag_id])
            self._after_mutation(f"已添加标签“{name}”")
        else:
            self.collections.remove_tags([photo.id], [tag_id])
            self._after_mutation(f"已移除标签“{name}”")

    def _detail_create_tag(self) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        self._create_tag_interactive([photo.id])

    def _detail_album_toggle(self, album_id: int, add: bool) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        album = self.lib.collections_repo.get_album(album_id)
        name = album.name if album else ""
        if add:
            self.collections.add_to_album(album_id, [photo.id])
            self._after_mutation(f"已收进书籍《{name}》")
        else:
            self.collections.remove_from_album(album_id, [photo.id])
            self._after_mutation(f"已从书籍《{name}》移出（照片仍在照片库中）")

    def _detail_create_album(self) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        self._create_album_interactive([photo.id])

    def _open_current_file(self) -> None:
        photo = self._single_photo()
        if photo is None:
            return
        if not os.path.isfile(photo.path):
            QMessageBox.information(self, "原文件缺失", "找不到原文件，它可能已被移动、改名或删除。")
            return
        open_with_default(photo.path)

    def _reveal_current(self) -> None:
        photo = self._single_photo()
        if photo is not None:
            reveal_in_explorer(photo.path)

    def _relink_current(self) -> None:
        photo = self._single_photo()
        if photo is not None:
            self._relink_photo(photo)

    def _relink_photo(self, photo: Photo) -> None:
        start = os.path.dirname(photo.path) if os.path.isdir(os.path.dirname(photo.path)) else ""
        path, _ = QFileDialog.getOpenFileName(self, "重新定位照片原文件", start, ALL_MEDIA_FILTER)
        if not path:
            return
        try:
            updated = self.maintenance.relink_photo(photo.id, path)
        except ValueError as exc:
            QMessageBox.warning(self, "无法重新定位", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "无法重新定位", f"读取文件时出错：{exc}")
            return
        self._after_mutation(f"已重新定位：{updated.filename}")

    # ==================================================================
    # 大图查看
    # ==================================================================
    def _open_viewer_current(self) -> None:
        photo = self._single_photo() or self.grid.current_photo()
        if photo is not None:
            self._open_viewer(photo.id)

    def _open_viewer(self, photo_id: int) -> None:
        photos = self.grid.photos()
        if not photos:
            return
        index = next((i for i, p in enumerate(photos) if p.id == photo_id), -1)
        if index < 0:
            return
        photo = photos[index]
        if photo.missing:
            QMessageBox.information(
                self, "文件缺失",
                "这张照片的原文件已不在原来的位置。\n可以在右侧点击“重新定位…”，或重新扫描所在文件夹。",
            )
            return
        viewer = PhotoViewer(photos, index, self.previews, self)
        viewer.exec()
        viewer.deleteLater()

    # ==================================================================
    # 工具
    # ==================================================================
    def _open_duplicates(self) -> None:
        if self._scan_task is not None:
            self._set_status("扫描进行中，请稍候再查找重复照片")
            return
        if self._counts_cache.get("all", 0) == 0:
            QMessageBox.information(self, "查找重复照片", "照片库里还没有照片。")
            return
        dialog = DuplicatesDialog(self.maintenance, self)
        dialog.changed.connect(lambda: self._after_mutation("已移出重复照片（原文件保留在磁盘上）"))
        dialog.exec()
        dialog.deleteLater()

    def _open_organizer(self) -> None:
        if self._scan_task is not None:
            self._set_status("扫描进行中，请稍候再整理照片")
            return
        if self._counts_cache.get("all", 0) == 0:
            QMessageBox.information(self, "整理照片", "照片库里还没有照片。")
            return
        sources = self.lib.sources.list_all()
        default_root = sources[0].path if sources else ""
        dialog = OrganizeDialog(
            self.organizer, self.grid.photos(), self._counts_cache.get("all", 0), default_root, self
        )
        dialog.changed.connect(lambda: self._after_mutation("照片已整理，可在“整理照片”中撤销上一次整理"))
        dialog.exec()
        dialog.deleteLater()
        self._refresh_all(preserve_selection=True, keep_scroll=True)

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.paths, self)
        dialog.cacheCleared.connect(self._on_cache_cleared)
        dialog.exec()
        dialog.deleteLater()

    def _on_cache_cleared(self) -> None:
        self.thumbs.clear_memory()
        self.previews.clear_memory()
        self.grid.viewport().update()
        self.detail.set_photos(self.grid.selected_photos())
        self._set_status("图片缓存已清理，浏览时会自动重新生成")

    # ==================================================================
    # 关闭
    # ==================================================================
    def closeEvent(self, event) -> None:  # noqa: N802
        if self._scan_task is not None:
            self._scan_task.cancel()
        self.thumbs.shutdown()
        self.previews.shutdown()
        QThreadPool.globalInstance().waitForDone(1500)
        super().closeEvent(event)
