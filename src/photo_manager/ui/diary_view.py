"""书内日记视图：一页页暖纸日记卡、日期印章与空日记引导页。"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..domain.models import Album, DiaryEntry
from ..services.diary import DiaryService
from . import theme
from .diary_editor import DiaryImageStore, RichDiaryReader

_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _date_parts(date_text: str) -> tuple[str, str, str]:
    """返回 (日, 年月, 星期)。"""
    try:
        dt = datetime.strptime(date_text, "%Y-%m-%d")
        return f"{dt.day:02d}", f"{dt.year}年{dt.month}月", _WEEKDAYS[dt.weekday()]
    except ValueError:
        return "--", date_text or "日期未知", ""


class DiaryEmptyIllustration(QWidget):
    """摊开的日记本、几行字和一支笔。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(320, 156)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # 柔和落影
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(112, 82, 48, 24))
        p.drawEllipse(QRectF(46, 124, 228, 20))
        # 左页
        left = QPainterPath()
        left.moveTo(160, 34)
        left.quadTo(116, 24, 62, 32)
        left.lineTo(56, 116)
        left.quadTo(112, 108, 160, 122)
        left.closeSubpath()
        # 右页
        right = QPainterPath()
        right.moveTo(160, 34)
        right.quadTo(204, 24, 258, 32)
        right.lineTo(264, 116)
        right.quadTo(208, 108, 160, 122)
        right.closeSubpath()
        for path, c1, c2 in ((left, "#F1E4D2", "#E8D8C2"), (right, "#FFFBF4", "#F5EDE1")):
            grad = QLinearGradient(0, 26, 0, 124)
            grad.setColorAt(0.0, QColor(c1))
            grad.setColorAt(1.0, QColor(c2))
            p.setBrush(QBrush(grad))
            p.setPen(QPen(QColor("#D9C7AF"), 1.4))
            p.drawPath(path)
        # 书脊阴影
        gutter = QLinearGradient(146, 0, 174, 0)
        gutter.setColorAt(0.0, QColor(110, 78, 48, 0))
        gutter.setColorAt(0.5, QColor(110, 78, 48, 58))
        gutter.setColorAt(1.0, QColor(110, 78, 48, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(gutter))
        p.drawRect(QRectF(146, 33, 28, 88))
        # 横线
        p.setPen(QPen(QColor("#D9C9B4"), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i in range(5):
            y = 52 + i * 12
            p.drawLine(QPointF(78, y - 3), QPointF(138, y + 1))
            p.drawLine(QPointF(182, y + 1), QPointF(242, y - 3))
        # 手写文字线条（赭墨色）
        p.setPen(QPen(QColor("#9A7C62"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(82, 54), QPointF(130, 56))
        p.drawLine(QPointF(82, 66), QPointF(122, 68))
        p.drawLine(QPointF(82, 78), QPointF(128, 81))
        p.setPen(QPen(QColor(theme.ACCENT), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(186, 56), QPointF(230, 53))
        p.drawLine(QPointF(186, 68), QPointF(220, 66))
        # 小太阳 / 贴纸
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawEllipse(QPointF(230, 90), 6.5, 6.5)
        p.setBrush(QColor("#E7B759"))
        p.drawEllipse(QPointF(204, 93), 3.2, 3.2)
        # 斜放的笔
        p.save()
        p.translate(246, 78)
        p.rotate(38)
        p.setPen(QPen(QColor("#5C4634"), 1.0))
        p.setBrush(QColor("#C4532D"))
        p.drawRoundedRect(QRectF(-7, -55, 14, 82), 5, 5)
        p.setBrush(QColor("#F6E9D6"))
        p.drawRect(QRectF(-7, 24, 14, 12))
        p.setBrush(QColor("#3D3026"))
        p.drawPolygon([QPointF(-7, 36), QPointF(7, 36), QPointF(0, 49)])
        p.setBrush(QColor("#E7B759"))
        p.drawRect(QRectF(-7, -58, 14, 8))
        p.restore()
        p.end()


class DiaryEmptyState(QWidget):
    newRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(0)
        lay.setContentsMargins(32, 24, 32, 56)
        lay.addWidget(DiaryEmptyIllustration(self), 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(12)
        self.title = QLabel("这本书还没有 Life Journey")
        self.title.setObjectName("emptyTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(12)
        self.desc = QLabel(
            "把今天写下来，再把喜欢的照片夹进句子之间。\n"
            "每一篇 Life Journey 都有日期、可自由修改的标题、文字和可以换的字体——像一本真正的手帐。"
        )
        self.desc.setObjectName("emptyDesc")
        self.desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc.setFixedWidth(560)
        lay.addWidget(self.desc, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(22)
        self.button = QPushButton("✎  写第一篇 Life Journey")
        self.button.setObjectName("primaryButton")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setMinimumWidth(180)
        self.button.clicked.connect(self.newRequested.emit)
        lay.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(14)
        self.hint = QLabel("文字只保存在本地 · 插入的照片仍留在原处，不会被复制或修改")
        self.hint.setObjectName("emptyHint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignHCenter)


class DiaryEntryCard(QFrame):
    def __init__(self, entry: DiaryEntry, album: Album, images: DiaryImageStore, parent: QWidget | None = None):
        super().__init__(parent)
        self.entry = entry
        self.album = album
        self.setObjectName("diaryEntryCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 20, 28, 18)
        v.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        day, year_month, weekday = _date_parts(entry.entry_date)
        self.day_label = QLabel(day)
        self.day_label.setStyleSheet(
            f"font-family: Georgia; font-size: 38px; font-weight: 700; color: {theme.ACCENT};"
        )
        self.day_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        self.day_label.setFixedWidth(58)
        header.addWidget(self.day_label, 0, Qt.AlignmentFlag.AlignTop)
        date_col = QVBoxLayout()
        date_col.setSpacing(1)
        ym_label = QLabel(year_month)
        ym_label.setStyleSheet("font-size: 12px; font-weight: 700; color: #6C5C4C;")
        date_col.addWidget(ym_label)
        wd_label = QLabel(weekday)
        wd_label.setObjectName("mutedLabel")
        date_col.addWidget(wd_label)
        date_col.addStretch(1)
        header.addLayout(date_col)
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet("background: #EADFCF; border: none;")
        header.addSpacing(4)
        header.addWidget(line)
        header.addSpacing(4)
        self.title_label = QLabel(DiaryService.display_title(entry))
        self.title_label.setFont(theme.serif_font(25, True))
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet(f"color: {theme.TEXT};")
        self.title_label.setSizePolicy(self.title_label.sizePolicy().horizontalPolicy(), self.title_label.sizePolicy().verticalPolicy())
        header.addWidget(self.title_label, 1)
        self.btn_edit = QPushButton("编辑")
        self.btn_edit.setObjectName("smallButton")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setToolTip("修改这一篇的文字、字体、取景或照片")
        self.btn_delete = QPushButton("删除")
        self.btn_delete.setObjectName("dangerSmall")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setToolTip("删除这一篇 Life Journey（照片仍保留在照片库与这本书中）")
        header.addWidget(self.btn_edit, 0, Qt.AlignmentFlag.AlignTop)
        header.addWidget(self.btn_delete, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(header)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: #EFE5D7; border: none;")
        v.addWidget(sep)

        self.reader = RichDiaryReader(self)
        self.reader.set_content(entry.content_html, images.images_for_html(entry.content_html))
        v.addWidget(self.reader)


class DiaryView(QWidget):
    """当前书籍的 Life Journey 列表（按日期新→旧）；没有内容时显示引导页。"""

    newEntryRequested = Signal()
    editEntryRequested = Signal(int)
    deleteEntryRequested = Signal(int)

    def __init__(self, library, diary: DiaryService, images: DiaryImageStore, parent: QWidget | None = None):
        super().__init__(parent)
        self.lib = library
        self.diary = diary
        self.images = images
        self.album: Album | None = None
        self.entries: list[DiaryEntry] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.stack = QStackedWidget()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        pal = self.scroll.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
        pal.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        self.scroll.setPalette(pal)
        self.scroll.viewport().setAutoFillBackground(False)
        self.host = QWidget()
        self.host.setObjectName("diaryScrollHost")
        self.host_layout = QVBoxLayout(self.host)
        self.host_layout.setContentsMargins(24, 8, 24, 30)
        self.host_layout.setSpacing(18)
        self.host_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.host)
        self.empty = DiaryEmptyState()
        self.stack.addWidget(self.scroll)
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack)
        self.empty.newRequested.connect(self.newEntryRequested.emit)

    def set_book(self, album: Album, keep_scroll: bool = False) -> None:
        self.album = album
        self.entries = self.diary.entries(album.id)
        scroll_val = self.scroll.verticalScrollBar().value()
        while self.host_layout.count():
            item = self.host_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        if not self.entries:
            self.stack.setCurrentIndex(1)
            return
        for entry in self.entries:
            card = DiaryEntryCard(entry, album, self.images)
            card.btn_edit.clicked.connect(lambda checked=False, eid=entry.id: self.editEntryRequested.emit(eid))
            card.btn_delete.clicked.connect(lambda checked=False, eid=entry.id: self.deleteEntryRequested.emit(eid))
            self.host_layout.addWidget(card)
        self.host_layout.addStretch(1)
        self.stack.setCurrentIndex(0)
        if keep_scroll:
            self.scroll.verticalScrollBar().setValue(scroll_val)
        else:
            self.scroll.verticalScrollBar().setValue(0)
