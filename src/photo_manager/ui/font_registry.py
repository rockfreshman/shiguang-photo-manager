"""随软件分发的免费日记字体（全部 SIL Open Font License 1.1，见 resources/fonts/licenses/）。

启动后在界面线程调用 available_diary_fonts()，把字体注册到 Qt 字体数据库，
日记编辑器的字体下拉、正文渲染与保存的 HTML 都使用这些真实字体族名。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

FONTS_DIR = Path(__file__).resolve().parents[1] / "resources" / "fonts"


@dataclass(frozen=True)
class DiaryFontSpec:
    family: str          # TTF 内的真实字体族名（default 为系统字体）
    display: str         # 下拉里显示的中文名
    note: str            # 风格说明
    file: str | None     # 字体文件名；None 表示系统自带默认正文字体
    group: str           # body / brush / hand / display / latin


DIARY_FONT_SPECS: tuple[DiaryFontSpec, ...] = (
    DiaryFontSpec("Microsoft YaHei UI", "微软雅黑 · 默认正文", "清晰耐看，适合长文", None, "body"),
    DiaryFontSpec("LXGW WenKai Lite", "霞鹜文楷 · 温润书卷", "像在纸质笔记本上写字，适合长篇手帐", "LXGWWenKaiLite-Regular.ttf", "body"),
    DiaryFontSpec("Ma Shan Zheng", "马善政 · 毛笔楷书", "饱满的毛笔楷书，写心情与标题都好看", "MaShanZheng-Regular.ttf", "brush"),
    DiaryFontSpec("Long Cang", "龙藏 · 行书手写", "潇洒的行书手写，随手记的感觉", "LongCang-Regular.ttf", "brush"),
    DiaryFontSpec("Zhi Mang Xing", "志莽 · 连笔行书", "连笔行书，写一段小诗或摘抄正合适", "ZhiMangXing-Regular.ttf", "brush"),
    DiaryFontSpec("Liu Jian Mao Cao", "柳建 · 狂草花体", "最花哨的狂草，适合一两个醒目的词", "LiuJianMaoCao-Regular.ttf", "brush"),
    DiaryFontSpec("ZCOOL KuaiLe", "站酷快乐体 · 俏皮手账", "圆润俏皮，像彩色手账上的字", "ZCOOLKuaiLe-Regular.ttf", "hand"),
    DiaryFontSpec("ZCOOL XiaoWei", "站酷小薇体 · 清雅文艺", "清瘦文艺的印刷感，适合短句", "ZCOOLXiaoWei-Regular.ttf", "display"),
    DiaryFontSpec("ZCOOL QingKe HuangYou", "站酷黄油体 · 复古招牌", "粗圆的复古招牌字，适合强调", "ZCOOLQingKeHuangYou-Regular.ttf", "display"),
    DiaryFontSpec("Great Vibes", "Great Vibes · 英文花体", "优雅的英文连笔花体，适合英文标题", "GreatVibes-Regular.ttf", "latin"),
    DiaryFontSpec("Pacifico", "Pacifico · 英文圆体", "圆润复古的英文手写", "Pacifico-Regular.ttf", "latin"),
    DiaryFontSpec("Abril Fatface", "Abril Fatface · 英文衬线", "时装杂志式粗衬线，适合英文装饰", "AbrilFatface-Regular.ttf", "latin"),
)

DEFAULT_BODY_FAMILY = "Microsoft YaHei UI"
_available_cache: list[DiaryFontSpec] | None = None


def available_diary_fonts() -> list[DiaryFontSpec]:
    """注册并返回当前实际可用的字体（缺文件的字体会被自动跳过）。"""
    global _available_cache
    if _available_cache is not None:
        return list(_available_cache)
    result: list[DiaryFontSpec] = []
    for spec in DIARY_FONT_SPECS:
        if spec.file is None:
            result.append(spec)
            continue
        path = FONTS_DIR / spec.file
        if not path.is_file():
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            continue
        families = QFontDatabase.applicationFontFamilies(font_id)
        real_family = families[0] if families else spec.family
        result.append(replace(spec, family=real_family))
    _available_cache = result
    return list(result)


def make_diary_font(family: str, pixel_size: int = 16, bold: bool = False, italic: bool = False) -> QFont:
    font = QFont(family)
    font.setFamilies([family, DEFAULT_BODY_FAMILY, "Segoe UI"])
    font.setPixelSize(max(8, int(pixel_size)))
    font.setBold(bool(bold))
    font.setItalic(bool(italic))
    return font


def font_spec_by_family(family: str) -> DiaryFontSpec | None:
    for spec in available_diary_fonts():
        if spec.family == family:
            return spec
    return None


def font_file_count() -> tuple[int, int]:
    """返回 (可用字体数, 字体文件总数)，供自检/设置显示。"""
    return len(available_diary_fonts()), len(DIARY_FONT_SPECS)
