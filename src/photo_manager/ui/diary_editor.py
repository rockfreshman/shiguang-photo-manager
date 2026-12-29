"""日记编辑器、书页渲染器、照片选择器与日记图片仓库。"""
from __future__ import annotations

import math
import re
import warnings
from collections import OrderedDict
from datetime import datetime

from PySide6.QtCore import QDate, QEvent, QPointF, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QImage,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextImageFormat,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.thumbnails import ensure_preview, preview_path, thumb_path
from ..domain.models import Album, DiaryEntry, Photo
from ..services.diary import DiaryService, photo_ids_in_html
from ..services.library import Library
from . import theme
from .font_registry import (
    DEFAULT_BODY_FAMILY,
    DiaryFontSpec,
    available_diary_fonts,
    font_spec_by_family,
    make_diary_font,
)
from .workers import ImageProvider

_PHOTO_REF = re.compile(r"photo:(\d+)")

# 字号选项：显示名 → 磅值（96 DPI 下 12pt ≈ 16px）
FONT_SIZE_OPTIONS: list[tuple[str, float]] = [
    ("小", 9.5), ("标准", 12.0), ("大", 15.0), ("特大", 19.0),
]


# ---------------------------------------------------------------------------
# 图片仓库：把照片库照片解析成富文本文档可用的 QImage
# ---------------------------------------------------------------------------
class DiaryImageStore:
    """供日记编辑器/书页共用的图片仓库；照片只读，预览缓存缺省时同步补齐。"""

    def __init__(self, library: Library, previews: ImageProvider | None = None, max_items: int = 48):
        self.lib = library
        self.previews = previews
        self._cache: OrderedDict[int, QImage] = OrderedDict()
        self._max = max_items

    def image_for_id(self, photo_id: int) -> QImage:
        if photo_id in self._cache:
            self._cache.move_to_end(photo_id)
            return self._cache[photo_id]
        photo = self.lib.photos.get(photo_id)
        img: QImage | None = None
        if photo is None or photo.missing:
            img = self._placeholder("这张照片已不在照片库中")
        else:
            try:
                if photo.thumb_key:
                    pv = preview_path(photo.thumb_key, self.lib.paths)
                    if not pv.is_file():
                        ensure_preview(photo, self.lib.paths)
                    if pv.is_file():
                        img = QImage(str(pv))
                    if img is None or img.isNull():
                        tp = thumb_path(photo.thumb_key, self.lib.paths)
                        if tp.is_file():
                            img = QImage(str(tp))
            except Exception:
                img = None
            if img is None or img.isNull():
                img = self._placeholder("这张照片暂时无法显示")
        self._cache[photo_id] = img
        while len(self._cache) > self._max:
            self._cache.popitem(last=False)
        return img

    def images_for_html(self, html: str) -> dict[int, QImage]:
        return {pid: self.image_for_id(pid) for pid in photo_ids_in_html(html)}

    @staticmethod
    def _placeholder(text: str) -> QImage:
        img = QImage(900, 520, QImage.Format.Format_RGB32)
        img.fill(QColor("#F1E9DE"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor("#D5C5B0"), 2.0, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(26, 26, 848, 468), 18, 18)
        p.setFont(theme.serif_font(34, True))
        p.setPen(QColor("#9C8D7A"))
        p.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, text)
        p.end()
        return img


# ---------------------------------------------------------------------------
# 富文本编辑器：支持混合字体、对齐、行内嵌入照片
# ---------------------------------------------------------------------------
class RichDiaryEdit(QTextEdit):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._images: dict[int, QImage] = {}
        self.setAcceptRichText(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setObjectName("diaryEditor")
        self.setPlaceholderText(
            "今天发生了什么？写下来吧……\n\n"
            "可以把光标放在句子之间，点上方「＋ 插入照片」，让照片和文字穿插在同一页里。"
        )
        self.setFont(make_diary_font(DEFAULT_BODY_FAMILY, 16))
        self.document().setDefaultFont(make_diary_font(DEFAULT_BODY_FAMILY, 16))
        self.document().setDocumentMargin(2)
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def register_image(self, photo_id: int, image: QImage) -> None:
        if image is None or image.isNull():
            return
        self._images[int(photo_id)] = image
        self.document().addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(f"photo:{int(photo_id)}"), image
        )

    def loadResource(self, resource_type: int, url: QUrl):  # noqa: N802
        if resource_type == QTextDocument.ResourceType.ImageResource:
            m = _PHOTO_REF.search(url.toString())
            if m:
                return self._images.get(int(m.group(1)), QImage())
        return super().loadResource(resource_type, url)

    def insert_photo(self, photo_id: int, image: QImage, display_width: float = 400.0) -> None:
        if image is None or image.isNull():
            return
        self.register_image(photo_id, image)
        iw, ih = max(1, image.width()), max(1, image.height())
        avail = max(200.0, float(self.viewport().width()) - 56.0)
        w = min(display_width, avail)
        h = w * ih / iw
        max_h = 360.0
        if h > max_h:
            h = max_h
            w = h * iw / ih
        image_format = QTextImageFormat()
        image_format.setName(f"photo:{int(photo_id)}")
        image_format.setWidth(float(round(w, 2)))
        image_format.setHeight(float(round(h, 2)))
        cursor = self.textCursor()
        previous_char_format = self.currentCharFormat()
        cursor.beginEditBlock()
        cursor.insertImage(image_format)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.setCurrentCharFormat(previous_char_format)
        self.ensureCursorVisible()

    def load_html(self, html: str, images: dict[int, QImage]) -> None:
        for pid, img in images.items():
            self.register_image(pid, img)
        self.setHtml(html or "")

    def clean_plain_text(self) -> str:
        return self.toPlainText().replace("\ufffc", "").strip()

    def photo_ids(self) -> list[int]:
        return photo_ids_in_html(self.toHtml())


# ---------------------------------------------------------------------------
# 书页阅读器：只读渲染富文本与内嵌照片，高度随内容自适应
# ---------------------------------------------------------------------------
class RichDiaryReader(QTextBrowser):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._images: dict[int, QImage] = {}
        self._fitting = False
        self.setObjectName("diaryReader")
        self.setReadOnly(True)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(0)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        self.setPalette(pal)
        self.viewport().setAutoFillBackground(False)
        self.setAutoFillBackground(False)

    def set_content(self, html: str, images: dict[int, QImage]) -> None:
        self._images = dict(images)
        for pid, img in images.items():
            self.document().addResource(
                QTextDocument.ResourceType.ImageResource, QUrl(f"photo:{int(pid)}"), img
            )
        self.setHtml(html or "")
        self._fit_height()

    def loadResource(self, resource_type: int, url: QUrl):  # noqa: N802
        if resource_type == QTextDocument.ResourceType.ImageResource:
            m = _PHOTO_REF.search(url.toString())
            if m:
                return self._images.get(int(m.group(1)), QImage())
        return super().loadResource(resource_type, url)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_height()

    def _fit_height(self) -> None:
        if self._fitting:
            return
        self._fitting = True
        try:
            width = max(120, self.viewport().width())
            doc = self.document()
            doc.setTextWidth(float(width))
            target = int(math.ceil(doc.size().height())) + 4
            if abs(self.height() - target) > 1:
                self.setFixedHeight(target)
        finally:
            self._fitting = False


# ---------------------------------------------------------------------------
# 选照片插入：从照片库挑选一张，插入到日记正文光标处
# ---------------------------------------------------------------------------
class DiaryPhotoPickerDialog(QDialog):
    def __init__(self, library: Library, thumbs: ImageProvider, parent: QWidget | None = None):
        super().__init__(parent)
        self.lib = library
        self.thumbs = thumbs
        self.picked_photo_id: int | None = None
        self._key_items: dict[str, list[QListWidgetItem]] = {}
        self.setWindowTitle("插入照片")
        self.resize(920, 640)
        self.setMinimumSize(760, 520)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(10)
        title = QLabel("插入一张照片")
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        v.addWidget(title)
        sub = QLabel("单击选择照片，再点「插入这张照片」或双击即可放进 Life Journey 光标处。照片会同时收进这本书；原文件不会被修改。")
        sub.setObjectName("mutedLabel")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.list = QListWidget()
        self.list.setObjectName("diaryPhotoPicker")
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setFlow(QListView.Flow.LeftToRight)
        self.list.setWrapping(True)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setIconSize(QSize(116, 86))
        self.list.setGridSize(QSize(140, 128))
        self.list.setSpacing(4)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.addWidget(self.list, 1)

        photos = sorted(
            library.photos.list_all(include_missing=False),
            key=lambda p: (p.taken_at or "", p.id), reverse=True,
        )
        for photo in photos:
            item = QListWidgetItem(photo.filename)
            item.setData(Qt.ItemDataRole.UserRole, photo.id)
            item.setToolTip(f"{photo.filename}\n{photo.taken_at or '日期未知'}")
            item.setSizeHint(QSize(132, 120))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            pm = thumbs.cached(photo.thumb_key)
            if pm is not None:
                item.setIcon(QIcon(pm))
            else:
                thumbs.request(photo)
                if photo.thumb_key:
                    self._key_items.setdefault(photo.thumb_key, []).append(item)
            self.list.addItem(item)
        if not photos:
            hint = QLabel("照片库里还没有照片，先去导入照片再回来写 Life Journey 吧。")
            hint.setObjectName("mutedLabel")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(hint)
        self.thumbs.ready.connect(self._on_thumb_ready)
        self.list.itemSelectionChanged.connect(self._on_selection_changed)
        self.list.itemDoubleClicked.connect(self._on_double_clicked)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.count_label = QLabel(f"共 {len(photos)} 张可选照片")
        self.count_label.setObjectName("mutedLabel")
        footer.addWidget(self.count_label)
        footer.addStretch(1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        footer.addWidget(btn_cancel)
        self.btn_insert = QPushButton("插入这张照片")
        self.btn_insert.setObjectName("primaryButton")
        self.btn_insert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert.setEnabled(False)
        self.btn_insert.clicked.connect(self._accept_selected)
        footer.addWidget(self.btn_insert)
        v.addLayout(footer)

    def _on_thumb_ready(self, key: str) -> None:
        items = self._key_items.get(key)
        if not items:
            return
        pm = self.thumbs.cached(key)
        if pm is not None:
            icon = QIcon(pm)
            for item in items:
                item.setIcon(icon)
            self._key_items.pop(key, None)

    def _on_selection_changed(self) -> None:
        self.btn_insert.setEnabled(self.list.currentItem() is not None)

    def _on_double_clicked(self, item: QListWidgetItem) -> None:
        self.list.setCurrentItem(item)
        self._accept_selected()

    def _accept_selected(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.picked_photo_id = int(item.data(Qt.ItemDataRole.UserRole))
        self.accept()

    def done(self, result: int) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.thumbs.ready.disconnect(self._on_thumb_ready)
        except (RuntimeError, TypeError):
            pass
        super().done(result)


# ---------------------------------------------------------------------------
# 日记编辑对话框：日期、标题、字体/字号/加粗斜体下划线/对齐、照片穿插
# ---------------------------------------------------------------------------
class DiaryEditorDialog(QDialog):
    def __init__(
        self,
        library: Library,
        diary: DiaryService,
        images: DiaryImageStore,
        thumbs: ImageProvider,
        album: Album,
        entry: DiaryEntry | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.lib = library
        self.diary = diary
        self.images = images
        self.thumbs = thumbs
        fresh = library.collections_repo.get_album(album.id)
        self.album: Album = fresh or album
        self.entry = entry
        self.saved_entry: DiaryEntry | None = None
        self._syncing = False
        self.fonts: list[DiaryFontSpec] = available_diary_fonts()
        self._fonts_by_family = {f.family: f for f in self.fonts}

        self.setWindowTitle(f"Life Journey · 《{self.album.name}》")
        self.resize(1180, 790)
        self.setMinimumSize(1020, 700)
        self._build_ui()
        self._load_initial()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(10)
        title = QLabel(f"Life Journey · 《{self.album.name}》")
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        root.addWidget(title)
        sub = QLabel("写下这一刻的日期、标题和正文；用下方字体工具换不同风格的字，把照片插进句子之间。每篇的标题都可以自由修改，留空会用日期作标题。")
        sub.setObjectName("mutedLabel")
        sub.setWordWrap(True)
        root.addWidget(sub)

        # 日期 + 标题
        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        date_label = QLabel("日期")
        date_label.setObjectName("metaKey")
        meta_row.addWidget(date_label)
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setFixedWidth(138)
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setToolTip("这篇 Life Journey 的日期（可点右侧箭头选日历）")
        meta_row.addWidget(self.date_edit)
        meta_row.addSpacing(6)
        title_label = QLabel("标题")
        title_label.setObjectName("metaKey")
        meta_row.addWidget(title_label)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("给这一页起个标题（留空就用日期当标题）")
        self.title_edit.setMaxLength(80)
        meta_row.addWidget(self.title_edit, 1)
        root.addLayout(meta_row)

        # 格式工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        flabel = QLabel("字体")
        flabel.setObjectName("metaKey")
        toolbar.addWidget(flabel)
        self.font_combo = QComboBox()
        self.font_combo.setMinimumWidth(250)
        self.font_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.font_combo.setMaxVisibleItems(14)
        self.font_combo.setToolTip("选择字体后会应用到选中的文字；没选中文字时，之后输入的文字都使用这种字体")
        for i, spec in enumerate(self.fonts):
            self.font_combo.addItem(spec.display, spec.family)
            self.font_combo.setItemData(i, spec.note, Qt.ItemDataRole.ToolTipRole)
            item_font = make_diary_font(spec.family, 15)
            self.font_combo.setItemData(i, item_font, Qt.ItemDataRole.FontRole)
        toolbar.addWidget(self.font_combo)

        self.size_combo = QComboBox()
        self.size_combo.setFixedWidth(86)
        for label, pts in FONT_SIZE_OPTIONS:
            self.size_combo.addItem(label, pts)
        self.size_combo.setToolTip("字号")
        toolbar.addWidget(self.size_combo)
        toolbar.addSpacing(4)

        self.btn_bold = self._fmt_button("B", "加粗")
        f = self.btn_bold.font()
        f.setBold(True)
        self.btn_bold.setFont(f)
        self.btn_bold.setCheckable(True)
        self.btn_bold.clicked.connect(self._on_bold_clicked)
        toolbar.addWidget(self.btn_bold)
        self.btn_italic = self._fmt_button("I", "斜体")
        f = self.btn_italic.font()
        f.setItalic(True)
        self.btn_italic.setFont(f)
        self.btn_italic.setCheckable(True)
        self.btn_italic.clicked.connect(self._on_italic_clicked)
        toolbar.addWidget(self.btn_italic)
        self.btn_underline = self._fmt_button("U", "下划线")
        f = self.btn_underline.font()
        f.setUnderline(True)
        self.btn_underline.setFont(f)
        self.btn_underline.setCheckable(True)
        self.btn_underline.clicked.connect(self._on_underline_clicked)
        toolbar.addWidget(self.btn_underline)
        toolbar.addSpacing(4)

        self.align_group = QButtonGroup(self)
        self.align_group.setExclusive(True)
        self.align_buttons: list[QToolButton] = []
        for idx, (text, tip, align) in enumerate((
            ("左", "左对齐", Qt.AlignmentFlag.AlignLeft),
            ("中", "居中对齐", Qt.AlignmentFlag.AlignHCenter),
            ("右", "右对齐", Qt.AlignmentFlag.AlignRight),
        )):
            b = self._fmt_button(text, tip)
            b.setCheckable(True)
            b.setProperty("align_flag", int(align.value))
            b.clicked.connect(lambda checked=False, a=align: self._on_align_clicked(a))
            self.align_group.addButton(b, idx)
            self.align_buttons.append(b)
            toolbar.addWidget(b)
        toolbar.addStretch(1)
        self.btn_insert_photo = QPushButton("＋  插入照片")
        self.btn_insert_photo.setObjectName("accentSmallButton")
        self.btn_insert_photo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert_photo.setToolTip("从照片库选一张照片，插入到正文光标所在的位置")
        self.btn_insert_photo.clicked.connect(self._insert_photo)
        toolbar.addWidget(self.btn_insert_photo)
        root.addLayout(toolbar)

        # 纸张与编辑器
        paper = QFrame()
        paper.setObjectName("diaryPaper")
        pl = QVBoxLayout(paper)
        pl.setContentsMargins(18, 14, 18, 14)
        self.editor = RichDiaryEdit(paper)
        pl.addWidget(self.editor, 1)
        root.addWidget(paper, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.hint_label = QLabel("字体来自随软件附带的免费开源字体 · 插入 Life Journey 的照片会同时收进这本书，原文件不会被修改")
        self.hint_label.setObjectName("mutedLabel")
        self.hint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer.addWidget(self.hint_label, 1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        footer.addWidget(btn_cancel)
        self.btn_save = QPushButton("保存 Life Journey")
        self.btn_save.setObjectName("primaryButton")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save)
        footer.addWidget(self.btn_save)
        root.addLayout(footer)

        self.font_combo.currentIndexChanged.connect(self._on_font_changed)
        self.size_combo.currentIndexChanged.connect(self._on_size_changed)
        self.editor.currentCharFormatChanged.connect(self._on_char_format_changed)
        self.editor.cursorPositionChanged.connect(self._sync_alignment)

    @staticmethod
    def _fmt_button(text: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("fmtButton")
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return b

    # ------------------------------------------------------------------
    def _load_initial(self) -> None:
        self._syncing = True
        try:
            if self.entry is not None:
                qd = QDate.fromString(self.entry.entry_date, "yyyy-MM-dd")
                if qd.isValid():
                    self.date_edit.setDate(qd)
                self.title_edit.setText(self.entry.title or "")
                self.editor.document().clearUndoRedoStacks()
                self.editor.load_html(self.entry.content_html, self.images.images_for_html(self.entry.content_html))
                start = self.editor.textCursor()
                start.movePosition(QTextCursor.MoveOperation.Start)
                self.editor.setTextCursor(start)
                self.editor.verticalScrollBar().setValue(0)
            else:
                self.editor.document().clearUndoRedoStacks()
                self.editor.setPlainText("")
                self.editor.setFont(make_diary_font(DEFAULT_BODY_FAMILY, 16))
                self.editor.document().setDefaultFont(make_diary_font(DEFAULT_BODY_FAMILY, 16))
            self._select_font_in_combo(DEFAULT_BODY_FAMILY)
            self._select_size_in_combo(12.0)
            self.align_buttons[0].setChecked(True)
            self.btn_bold.setChecked(False)
            self.btn_italic.setChecked(False)
            self.btn_underline.setChecked(False)
            if self.entry is None:
                fmt = QTextCharFormat()
                fmt.setFontFamilies([DEFAULT_BODY_FAMILY])
                fmt.setFontPointSize(12.0)
                self.editor.setCurrentCharFormat(fmt)
        finally:
            self._syncing = False
        self._on_char_format_changed(self.editor.currentCharFormat())
        self._sync_alignment()
        self.editor.setFocus()

    def _select_font_in_combo(self, family: str) -> None:
        idx = self.font_combo.findData(family)
        if idx < 0:
            idx = 0
        self.font_combo.blockSignals(True)
        self.font_combo.setCurrentIndex(idx)
        self.font_combo.blockSignals(False)

    def _select_size_in_combo(self, pts: float) -> None:
        idx = self.size_combo.findData(pts)
        if idx < 0:
            idx = 1
        self.size_combo.blockSignals(True)
        self.size_combo.setCurrentIndex(idx)
        self.size_combo.blockSignals(False)

    # ------------------------------------------------------------------ 格式操作
    def _merge_format(self, fmt: QTextCharFormat) -> None:
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _on_font_changed(self, index: int) -> None:
        if self._syncing or index < 0:
            return
        family = self.font_combo.itemData(index)
        if not family:
            return
        fmt = QTextCharFormat()
        fmt.setFontFamilies([family, DEFAULT_BODY_FAMILY])
        self._merge_format(fmt)

    def _on_size_changed(self, index: int) -> None:
        if self._syncing or index < 0:
            return
        pts = self.size_combo.itemData(index)
        if pts is None:
            return
        fmt = QTextCharFormat()
        fmt.setFontPointSize(float(pts))
        self._merge_format(fmt)

    def _on_bold_clicked(self, checked: bool) -> None:
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Bold if checked else QFont.Weight.Normal)
        self._merge_format(fmt)

    def _on_italic_clicked(self, checked: bool) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(bool(checked))
        self._merge_format(fmt)

    def _on_underline_clicked(self, checked: bool) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(bool(checked))
        self._merge_format(fmt)

    def _on_align_clicked(self, align: Qt.AlignmentFlag) -> None:
        self.editor.setAlignment(align)
        self.editor.setFocus()

    def _sync_alignment(self) -> None:
        align = self.editor.alignment()
        if align & Qt.AlignmentFlag.AlignHCenter:
            self.align_buttons[1].setChecked(True)
        elif align & Qt.AlignmentFlag.AlignRight:
            self.align_buttons[2].setChecked(True)
        else:
            self.align_buttons[0].setChecked(True)

    def _on_char_format_changed(self, fmt: QTextCharFormat) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            families = fmt.fontFamilies() if hasattr(fmt, "fontFamilies") else []
            family = ""
            if families:
                family = families[0]
            else:
                f = fmt.font()
                fams = f.families()
                family = fams[0] if fams else f.family()
            if family not in self._fonts_by_family and family != DEFAULT_BODY_FAMILY:
                family = DEFAULT_BODY_FAMILY
            self._select_font_in_combo(family)
            pt = fmt.fontPointSize()
            if pt and pt > 0:
                nearest = min(FONT_SIZE_OPTIONS, key=lambda opt: abs(opt[1] - pt))[1]
                self._select_size_in_combo(nearest)
            self.btn_bold.setChecked(fmt.fontWeight() >= QFont.Weight.Bold)
            self.btn_italic.setChecked(fmt.fontItalic())
            self.btn_underline.setChecked(fmt.fontUnderline())
        finally:
            self._syncing = False

    def _insert_photo(self) -> None:
        picker = DiaryPhotoPickerDialog(self.lib, self.thumbs, self)
        if picker.exec() != QDialog.DialogCode.Accepted or picker.picked_photo_id is None:
            picker.deleteLater()
            return
        pid = picker.picked_photo_id
        picker.deleteLater()
        photo = self.lib.photos.get(pid)
        if photo is None:
            return
        image = self.images.image_for_id(pid)
        self.editor.insert_photo(pid, image)
        self.editor.setFocus()

    # ------------------------------------------------------------------ 保存
    def _save(self) -> None:
        html = self.editor.toHtml()
        plain = self.editor.clean_plain_text()
        title = self.title_edit.text().strip()
        date_str = self.date_edit.date().toString("yyyy-MM-dd")
        try:
            if self.entry is None:
                saved = self.diary.create_entry(self.album.id, date_str, title, html, plain)
            else:
                saved = self.diary.update_entry(self.entry.id, date_str, title, html, plain)
        except ValueError as exc:
            QMessageBox.warning(self, "还不能保存", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "保存 Life Journey 失败", f"保存时出了点问题：{exc}")
            return
        self.saved_entry = saved
        self.accept()

    def done(self, result: int) -> None:
        super().done(result)
