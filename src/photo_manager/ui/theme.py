"""配色、图标与全局样式表 —— 「暖纸质画廊」浅色设计。

设计思路：
- 界面像一张暖色调的画廊墙面：奶油纸底、柔和的光晕与极淡的纸纹；
- 照片卡片是"装裱好的相纸"：暖白卡面、圆角、轻柔投影；
- 强调色使用柿子红（陶土色），文字用暖墨色，整体明亮、松弛、有呼吸感；
- 全屏查看照片时切换为深色影院底，让照片本身成为唯一焦点。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)

# ---------- 调色板（暖纸 · 画廊） ----------
BG0 = "#F5EEE2"        # 纸底 / 内容区底色
BG1 = "#FAF6EF"        # 侧栏 / 详情面板
BG2 = "#FFFDF9"        # 相纸白：卡片 / 输入框
BG3 = "#F3EADB"        # 悬停
BORDER = "#E7DBC9"
TEXT = "#2E2822"       # 暖墨色
MUTED = "#7D6F5E"
MUTED_DIM = "#B1A392"
ACCENT = "#C4532D"     # 柿子红 / 陶土
ACCENT_HOVER = "#A94320"
ACCENT_SOFT = "#F9E6DA"
STAR = "#D89524"
DANGER = "#B64A3D"
SUCCESS = "#4E8663"

# 画廊墙面渐变与光晕（供自绘背景与卡片使用）
PAPER_TOP = "#FBF6EE"
PAPER_MID = "#F5EEE3"
PAPER_BOTTOM = "#EEE4D5"
SHADOW_RGB = (118, 82, 48)


def qcolor(value: str, alpha: int = 255) -> QColor:
    c = QColor(value)
    c.setAlpha(alpha)
    return c


def serif_font(pixel: int = 20, bold: bool = False) -> QFont:
    """中文楷体 / 西文 Georgia 混排的标题字体（用于品牌与空状态大标题）。"""
    font = QFont("STKaiti")
    font.setFamilies(["STKaiti", "KaiTi", "FangSong", "Microsoft YaHei UI"])
    font.setPixelSize(pixel)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    return font


def number_font(pixel: int = 26, bold: bool = True) -> QFont:
    """数字用 Georgia，让统计数字像展览图录里的页码。"""
    font = QFont("Georgia")
    font.setFamilies(["Georgia", "Microsoft YaHei UI"])
    font.setPixelSize(pixel)
    if bold:
        font.setWeight(QFont.Weight.Bold)
    return font


# ---------- 运行时生成的小图标资源（每次启动刷新，随主题一起更新） ----------

def _save(pixmap: QPixmap, path: Path) -> None:
    pixmap.save(str(path), "PNG")


def ensure_assets(asset_dir: Path) -> Path:
    """生成下拉箭头、树形箭头、勾选、单选、搜索等 PNG（供 QSS / 图标使用）。"""
    asset_dir.mkdir(parents=True, exist_ok=True)

    # 下拉箭头：暖灰
    pm = QPixmap(20, 12)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#8D7E6C"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(3, 3), QPointF(10, 9), QPointF(17, 3)])
    p.end()
    _save(pm, asset_dir / "chevron_down.png")

    # 折叠箭头（浅色）
    pm = QPixmap(12, 20)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#B9AA96"), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(3.5, 4), QPointF(9, 10), QPointF(3.5, 16)])
    p.end()
    _save(pm, asset_dir / "chevron_right.png")

    # 菜单勾选
    pm = QPixmap(16, 16)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(ACCENT), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(3, 8.2), QPointF(6.6, 11.6), QPointF(13, 4.4)])
    p.end()
    _save(pm, asset_dir / "check.png")

    # 单选框：未选（暖灰描边 + 相纸白内芯）
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#B9AA96"), 3.2))
    p.setBrush(QColor("#FFFDF9"))
    p.drawEllipse(QPointF(16, 16), 11.6, 11.6)
    p.end()
    _save(pm, asset_dir / "radio_off.png")

    # 单选框：悬停
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(ACCENT), 3.2))
    p.setBrush(QColor("#FFF8F3"))
    p.drawEllipse(QPointF(16, 16), 11.6, 11.6)
    p.end()
    _save(pm, asset_dir / "radio_hover.png")

    # 单选框：选中（柿子红圆环 + 白芯）
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawEllipse(QPointF(16, 16), 13.5, 13.5)
    p.setBrush(QColor("#FFFDF9"))
    p.drawEllipse(QPointF(16, 16), 5.6, 5.6)
    p.end()
    _save(pm, asset_dir / "radio_on.png")

    # 放大镜（36px 物理像素，界面里按 2x 使用为 18px 逻辑）
    pm = QPixmap(36, 36)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#9E8F7C"), 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawEllipse(QPointF(15, 15), 8.2, 8.2)
    p.drawLine(QPointF(21.5, 21.5), QPointF(29.5, 29.5))
    p.end()
    _save(pm, asset_dir / "search.png")

    return asset_dir


def _draw_logo(p: QPainter, s: float) -> None:
    """在 (0,0)-(s,s) 的物理像素画布上绘制柿子橙圆角方形 + 镜头圆环。"""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    inset = s * 0.045
    rect = QRectF(inset, inset, s - 2 * inset, s - 2 * inset)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#F6B477"))
    grad.setColorAt(0.55, QColor("#E0854F"))
    grad.setColorAt(1.0, QColor("#C4532D"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(rect, s * 0.28, s * 0.28)
    cx, cy = s / 2, s / 2
    # 镜头外环
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#3A1D12"), s * 0.058))
    p.drawEllipse(QPointF(cx, cy), s * 0.235, s * 0.235)
    # 镜头内芯
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#3A1D12"))
    p.drawEllipse(QPointF(cx, cy), s * 0.112, s * 0.112)
    # 暖色高光
    p.setBrush(QColor("#FFF1DF"))
    p.drawEllipse(QPointF(cx - s * 0.07, cy - s * 0.075), s * 0.032, s * 0.032)


def make_app_icon(size: int = 64) -> QIcon:
    """柿子橙圆角方形 + 镜头圆环的应用图标（与暖纸画廊风格统一）。"""
    icon = QIcon()
    for scale in (1, 2):
        s = size * scale
        pm = QPixmap(s, s)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        _draw_logo(p, float(s))
        p.end()
        pm.setDevicePixelRatio(scale)
        icon.addPixmap(pm)
    return icon


def make_logo_pixmap(logical_size: int = 28, dpr: float = 2.0) -> QPixmap:
    """给品牌角标用的高清 Logo：physical = logical_size * dpr。"""
    phys = max(1, int(round(logical_size * dpr)))
    pm = QPixmap(phys, phys)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    _draw_logo(p, float(phys))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


# ---------- 样式表模板 ----------

_QSS = r"""
* { outline: none; }
QWidget {
    background: transparent;
    color: @TEXT@;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 13px;
}
QMainWindow, QDialog { background: @BG0@; }
QToolTip {
    background: #3B332B; color: #FFF9F0; border: 1px solid #54473B;
    padding: 5px 9px; border-radius: 6px; font-size: 12px;
}

/* ---- 顶栏：暖白画廊灯箱 ---- */
#topBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FDFAF5, stop:1 #F8F1E6);
    border-bottom: 1px solid @BORDER@;
}
#brandTitle {
    font-family: "STKaiti", "KaiTi", "Microsoft YaHei UI";
    font-size: 28px; font-weight: 700; color: #2A241E;
}
#brandSub { font-size: 11px; color: #9A8C7A; padding-top: 9px; }

/* ---- 按钮：温润的药丸 ---- */
QPushButton {
    background: @BG2@; border: 1px solid #E2D6C4; border-radius: 10px;
    padding: 6px 14px; color: @TEXT@; min-height: 18px;
}
QPushButton:hover { background: @BG3@; border-color: #D5C6B0; }
QPushButton:pressed { background: #ECDFCD; }
QPushButton:disabled { color: #C2B6A5; background: #F8F3EA; border-color: #EEE4D6; }
QPushButton#primaryButton {
    background: @ACCENT@; color: #FFF9F2; border: 1px solid @ACCENT@; font-weight: 700;
}
QPushButton#primaryButton:hover { background: @ACCENT_HOVER@; border-color: @ACCENT_HOVER@; }
QPushButton#primaryButton:pressed { background: #933A1B; border-color: #933A1B; }
QPushButton#primaryButton:disabled { background: #E4C9BC; color: #FFF9F2; border-color: #E4C9BC; }
QPushButton#dangerButton { color: @DANGER@; border-color: #EDC8C1; background: #FCEEEB; }
QPushButton#dangerButton:hover { background: #F9E1DC; border-color: #E5B3AA; }
QPushButton#ghostButton {
    background: transparent; border: 1px solid transparent; color: #4A4036; padding: 6px 11px;
}
QPushButton#ghostButton:hover { background: #F3EADD; border-color: #E5D9C7; }
QPushButton#ghostButton:disabled { color: #C2B6A5; background: transparent; border-color: transparent; }
QPushButton#smallButton {
    padding: 4px 11px; font-size: 12px; border-radius: 9px;
    background: @BG2@; border: 1px solid #E4D8C6;
}
QPushButton#smallButton:hover { background: #F7EFE3; border-color: #D6C6B0; }
QPushButton#smallButton:disabled { color: #C2B6A5; background: #F8F3EA; border-color: #EEE4D6; }
QPushButton#dangerSmall {
    padding: 4px 11px; font-size: 12px; border-radius: 9px;
    background: #FBEDE9; border: 1px solid #EFC9C1; color: @DANGER@;
}
QPushButton#dangerSmall:hover { background: #F8E0DA; border-color: #E4B3A9; }
QPushButton#dangerSmall:disabled { color: #D3B4AD; background: #F8F1EC; border-color: #EEE1D8; }
QPushButton#linkButton {
    background: transparent; border: none; color: @ACCENT@; padding: 2px 4px; text-align: left;
}
QPushButton#linkButton:hover { color: @ACCENT_HOVER@; }
QToolButton {
    background: transparent; border: 1px solid transparent; border-radius: 10px;
    padding: 5px 9px; color: @TEXT@;
}
QToolButton:hover { background: #F3EADD; border-color: #E5D9C7; }
QToolButton:pressed { background: #EADFCF; }
QToolButton::menu-indicator { image: none; width: 0; }
QToolButton#favButton {
    border: 1px solid #E3D6C3; border-radius: 10px; padding: 6px 14px;
    background: @BG2@; color: @MUTED@; min-height: 18px;
}
QToolButton#favButton:hover { border-color: #D3BDA8; color: @TEXT@; background: #FFFBF5; }
QToolButton#favButton:checked { color: @ACCENT@; border-color: #EAC3B0; background: #FBEAE0; }
QToolButton#moreButton {
    border: 1px solid #E2D6C4; border-radius: 10px; background: @BG2@;
    padding: 6px 11px; color: #4A4036;
}
QToolButton#moreButton:hover { background: #F5EDE1; border-color: #D5C6B0; }
QToolButton#moreButton:pressed { background: #ECDFCD; }
QToolButton#miniButton {
    border: 1px solid #E3D6C3; border-radius: 8px; background: @BG2@;
    padding: 1px 8px; color: @MUTED@; font-size: 14px; min-height: 18px;
}
QToolButton#miniButton:hover { color: @ACCENT@; border-color: #E3BFA9; background: #FFF8F2; }

/* ---- 输入 ---- */
QLineEdit, QComboBox {
    background: @BG2@; border: 1px solid #E2D6C4; border-radius: 10px;
    padding: 6px 11px; color: @TEXT@; selection-background-color: @ACCENT@; selection-color: #FFF9F2;
}
QLineEdit:hover, QComboBox:hover { border-color: #D3C3AD; }
QLineEdit:focus, QComboBox:focus { border-color: @ACCENT@; background: #FFFEFB; }
QLineEdit:disabled, QComboBox:disabled { color: #B8AB99; background: #F8F3EA; border-color: #EEE4D6; }
QLineEdit#searchEdit { border-radius: 16px; padding: 7px 12px; background: @BG2@; }
QLineEdit#searchEdit:focus { border-color: @ACCENT@; background: #FFFEFB; }
QComboBox { padding-right: 28px; }
QComboBox::drop-down { border: none; width: 26px; background: transparent; }
QComboBox::down-arrow { image: url("@ASSETS@/chevron_down.png"); width: 10px; height: 6px; }
QComboBox QAbstractItemView {
    background: #FFFDF9; color: @TEXT@; border: 1px solid #E2D6C4; outline: none;
    selection-background-color: @ACCENT_SOFT@; selection-color: @ACCENT@; padding: 5px;
}

/* ---- 侧栏（整体由 SidebarDelegate 自绘，这里只负责底色与边界） ---- */
QTreeWidget#sidebar {
    background: @BG1@; border: none; border-right: 1px solid @BORDER@; padding: 4px 4px;
}
QTreeWidget#sidebar::item { border: none; background: transparent; }
QTreeWidget#sidebar::branch { background: transparent; image: none; border-image: none; }

/* ---- 中间画廊（背景由 GalleryPane 自绘光晕与纸纹） ---- */
#centerPane { background: transparent; }
#gridHeader { background: transparent; }
#viewTitle { font-size: 20px; font-weight: 700; color: @TEXT@; }
#countLabel { color: @MUTED@; font-size: 12px; padding-top: 4px; }
#batchBar {
    background: rgba(255, 253, 248, 238); border: 1px solid #E9DCCA; border-radius: 16px;
}
#batchLabel { color: @ACCENT@; font-weight: 700; }
QListView#photoGrid { background: transparent; border: none; }
QListView#photoGrid::viewport { background: transparent; }

/* ---- 详情面板：暖白纸面 ---- */
QFrame#detailPanel {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FCF8F2, stop:1 #F6EFE4);
    border-left: 1px solid @BORDER@;
}
QLabel#sectionTitle { color: #9B8D7B; font-size: 11px; font-weight: 700; }
QLabel#mutedLabel { color: #8A7C6B; font-size: 12px; }
QLabel#detailTitle { font-size: 16px; font-weight: 700; color: @TEXT@; }
QLabel#bookTitle {
    font-family: "STKaiti", "KaiTi", "Microsoft YaHei UI";
    font-size: 25px; font-weight: 700; color: @TEXT@;
}
QLabel#metaKey { color: #918370; font-size: 12px; }
QLabel#metaValue { color: #3B342D; font-size: 12px; }
QLabel#metaPath { color: #9B8D7B; font-size: 11px; }
QLabel#errorBanner {
    color: @DANGER@; background: #FCEEEB; border: 1px solid #F0C9C1; border-radius: 10px;
    padding: 7px 10px; font-size: 12px;
}
QLabel#warnLabel {
    color: #8A6428; background: #FDF4E3; border: 1px solid #EDD9B0; border-radius: 10px;
    padding: 9px 11px; font-size: 12px;
}
QLabel#tipLabel { color: #8A7C6B; font-size: 12px; line-height: 155%; }
QLabel#recommendBadge {
    color: #B34E29; background: #FBE5D8; border: 1px solid #EFC8B4; border-radius: 9px;
    padding: 2px 8px; font-size: 11px; font-weight: 600;
}
QFrame#groupCard { background: #FFFCF8; border: 1px solid #E8DCCB; border-radius: 14px; }
QFrame#statCard { background: @BG2@; border: 1px solid #E9DFD0; border-radius: 14px; }
QLabel#statValue { font-family: "Georgia"; font-size: 27px; font-weight: 700; color: @TEXT@; }
QLabel#statName { color: #8A7C6B; font-size: 11px; }
QLabel#overviewBig { font-family: "Georgia"; font-size: 36px; font-weight: 700; color: @ACCENT@; }
QLabel#emptyTitle {
    font-family: "STKaiti", "KaiTi", "Microsoft YaHei UI";
    font-size: 32px; font-weight: 700; color: @TEXT@;
}
QLabel#emptyDesc { font-size: 13px; color: #7D6F5E; line-height: 175%; }
QLabel#emptyHint { font-size: 12px; color: #A69886; }

/* ---- 状态栏 ---- */
#statusBar { background: #F8F1E6; border-top: 1px solid @BORDER@; }
#statusLabel { color: #8A7C6B; font-size: 12px; }
#statusTask { color: #463D34; font-size: 12px; }

/* ---- 进度条 / 滚动条 ---- */
QProgressBar { background: #EAE0D1; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; }
QProgressBar::chunk { background: @ACCENT@; border-radius: 4px; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 2px 1px; }
QScrollBar::handle:vertical { background: #D8CBB8; min-height: 34px; border-radius: 4px; margin: 0 2px; }
QScrollBar::handle:vertical:hover { background: #C5B59F; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; border: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 1px 2px; }
QScrollBar::handle:horizontal { background: #D8CBB8; min-width: 34px; border-radius: 4px; margin: 2px 0; }
QScrollBar::handle:horizontal:hover { background: #C5B59F; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; background: none; border: none; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QAbstractScrollArea::corner { background: transparent; }
QScrollArea { border: none; background: transparent; }

/* ---- 菜单 ---- */
QMenu { background: #FFFDF9; border: 1px solid #E2D6C4; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 7px 24px 7px 14px; border-radius: 7px; color: @TEXT@; background: transparent; }
QMenu::item:selected { background: @ACCENT_SOFT@; color: @ACCENT@; }
QMenu::item:disabled { color: @MUTED_DIM@; }
QMenu::separator { height: 1px; background: #EFE5D7; margin: 5px 8px; }
QMenu::indicator { width: 14px; height: 14px; left: 6px; }
QMenu::indicator:checked { image: url("@ASSETS@/check.png"); }

/* ---- 表格 ---- */
QTableWidget {
    background: #FFFCF8; border: 1px solid #E8DCCB; border-radius: 12px;
    gridline-color: transparent; color: @TEXT@; alternate-background-color: #FBF7F0;
}
QTableWidget::item { padding: 4px 8px; border: none; }
QHeaderView::section {
    background: #F6EFE4; color: #8B7D6B; border: none; border-bottom: 1px solid #E8DCCB;
    padding: 7px 8px; font-weight: 600; font-size: 12px;
}
QTableCornerButton::section { background: #F6EFE4; border: none; }

/* ---- 单选框（圆点由资源图片提供） ---- */
QRadioButton { color: @TEXT@; spacing: 8px; }
QRadioButton::indicator { width: 16px; height: 16px; image: url("@ASSETS@/radio_off.png"); }
QRadioButton::indicator:hover { image: url("@ASSETS@/radio_hover.png"); }
QRadioButton::indicator:checked { image: url("@ASSETS@/radio_on.png"); }

/* ---- 滑动条（封面缩放） ---- */
QSlider::groove:horizontal { height: 5px; background: #E8DCCB; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @ACCENT@; border-radius: 2px; }
QSlider::handle:horizontal {
    background: @BG2@; border: 2px solid @ACCENT@; width: 16px; height: 16px;
    margin: -7px 0; border-radius: 10px;
}
QSlider::handle:horizontal:hover { background: @ACCENT_SOFT@; }
QSlider::handle:horizontal:disabled { border-color: #D8CBB8; background: #F5EEE3; }
QSlider::sub-page:horizontal:disabled { background: #D8CBB8; }

/* ---- 编辑封面：照片选择条 ---- */
QListWidget#coverPhotoStrip {
    background: #FFFCF8; border: 1px solid #E8DCCB; border-radius: 12px;
    padding: 4px; outline: none;
}
QListWidget#coverPhotoStrip::item {
    border: 2px solid transparent; border-radius: 8px; padding: 2px; color: @MUTED@;
}
QListWidget#coverPhotoStrip::item:hover { background: #F7EFE3; }
QListWidget#coverPhotoStrip::item:selected {
    background: @ACCENT_SOFT@; border: 2px solid @ACCENT@; color: @ACCENT@;
}

/* ---- 日记编辑与书页 ---- */
QDateEdit {
    background: @BG2@; border: 1px solid #E2D6C4; border-radius: 10px;
    padding: 6px 10px; color: @TEXT@; min-height: 18px;
}
QDateEdit:hover { border-color: #D3C3AD; }
QDateEdit:focus { border-color: @ACCENT@; background: #FFFEFB; }
QDateEdit::drop-down { border: none; width: 24px; background: transparent; }
QDateEdit::down-arrow { image: url("@ASSETS@/chevron_down.png"); width: 10px; height: 6px; }
QToolButton#fmtButton {
    border: 1px solid #E2D6C4; border-radius: 8px; background: @BG2@;
    padding: 5px 9px; color: @TEXT@; font-weight: 600; min-width: 20px;
}
QToolButton#fmtButton:hover { background: @BG3@; border-color: #D5C6B0; }
QToolButton#fmtButton:checked { background: @ACCENT_SOFT@; border-color: #E5BFA8; color: @ACCENT@; }
QPushButton#accentSmallButton {
    padding: 5px 12px; font-size: 12px; border-radius: 9px; font-weight: 600;
    background: #FBEAE0; border: 1px solid #EAC3B0; color: #B34E29;
}
QPushButton#accentSmallButton:hover { background: #F8E0D2; border-color: #E1B39A; }
QPushButton#bookTabButton {
    background: transparent; border: 1px solid transparent; border-radius: 15px;
    padding: 5px 13px; color: #7D6F5E; font-weight: 600; font-size: 13px;
}
QPushButton#bookTabButton:hover { background: #F2E9DC; color: @TEXT@; }
QPushButton#bookTabButton:checked {
    background: @BG2@; border: 1px solid #E8DCCB; color: @ACCENT@;
}
QFrame#diaryPaper { background: @BG2@; border: 1px solid #E8DCCB; border-radius: 16px; }
QTextEdit#diaryEditor {
    background: transparent; border: none; color: @TEXT@;
    selection-background-color: @ACCENT_SOFT@; selection-color: @ACCENT@;
}
QFrame#diaryEntryCard { background: #FFFDF9; border: 1px solid #E9DFD0; border-radius: 18px; }
QTextBrowser#diaryReader { background: transparent; border: none; color: @TEXT@; }
QListWidget#diaryPhotoPicker {
    background: #FFFCF8; border: 1px solid #E8DCCB; border-radius: 14px; padding: 6px; outline: none;
}
QListWidget#diaryPhotoPicker::item {
    border: 2px solid transparent; border-radius: 10px; padding: 5px; color: @MUTED@;
}
QListWidget#diaryPhotoPicker::item:hover { background: #F7EFE3; border-color: #EADFCF; }
QListWidget#diaryPhotoPicker::item:selected { background: @ACCENT_SOFT@; border: 2px solid @ACCENT@; color: @ACCENT@; }

/* ---- 对话框按钮 ---- */
QDialogButtonBox QPushButton { min-width: 72px; }

/* ---- 大图查看器：深色影院底，让照片成为唯一焦点 ---- */
QDialog#photoViewer { background: #12100D; }
#viewerTitle { color: #FBF3E8; font-size: 15px; font-weight: 600; background: transparent; }
#viewerInfo { color: #CDBFAD; font-size: 12px; background: transparent; }
#viewerHint { color: #8A7D6D; font-size: 12px; background: transparent; }
QPushButton#viewerNav {
    background: rgba(255, 244, 230, 24); border: none; border-radius: 26px;
    color: #F2E8DA; font-size: 30px; padding: 0 0 6px 0;
}
QPushButton#viewerNav:hover { background: rgba(255, 244, 230, 46); }
QToolButton#viewerClose {
    background: rgba(255, 244, 230, 24); border: none; border-radius: 18px;
    color: #F2E8DA; font-size: 15px; padding: 0;
}
QToolButton#viewerClose:hover { background: rgba(255, 244, 230, 52); }
"""


def build_qss(assets_dir: Path) -> str:
    asset_str = str(assets_dir.resolve()).replace("\\", "/")
    mapping = {
        "@BG0@": BG0, "@BG1@": BG1, "@BG2@": BG2, "@BG3@": BG3,
        "@BORDER@": BORDER, "@TEXT@": TEXT, "@MUTED@": MUTED, "@MUTED_DIM@": MUTED_DIM,
        "@ACCENT_SOFT@": ACCENT_SOFT, "@ACCENT_HOVER@": ACCENT_HOVER, "@ACCENT@": ACCENT,
        "@STAR@": STAR, "@DANGER@": DANGER, "@SUCCESS@": SUCCESS, "@ASSETS@": asset_str,
    }
    qss = _QSS
    for key, value in mapping.items():
        qss = qss.replace(key, value)
    return qss
