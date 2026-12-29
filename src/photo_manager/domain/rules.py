"""与文件格式、显示格式相关的纯规则。"""
from __future__ import annotations

import os

RAW_EXTENSIONS = frozenset({
    "cr2", "cr3", "crw", "nef", "nrw", "arw", "srf", "sr2", "dng", "orf", "rw2",
    "pef", "srw", "raf", "raw", "rwl", "3fr", "erf", "kdc", "mrw", "x3f", "iiq",
    "rwz", "mef", "mos", "dcr", "k25", "kdc", "pxn", "r3d",
})
JPEG_EXTENSIONS = frozenset({"jpg", "jpeg", "jpe", "jfif"})
OTHER_EXTENSIONS = frozenset({"png", "webp", "tif", "tiff", "bmp", "heic", "heif", "gif"})
SUPPORTED_EXTENSIONS = RAW_EXTENSIONS | JPEG_EXTENSIONS | OTHER_EXTENSIONS


def ext_of(path: str) -> str:
    return os.path.splitext(path)[1].lower().lstrip(".")


def is_raw_ext(ext: str) -> bool:
    return ext.lower() in RAW_EXTENSIONS


def is_supported_ext(ext: str) -> bool:
    return ext.lower() in SUPPORTED_EXTENSIONS


def format_kind(ext: str) -> str:
    e = ext.lower()
    if e in RAW_EXTENSIONS:
        return "raw"
    if e in JPEG_EXTENSIONS:
        return "jpeg"
    return "other"


def badge_text(ext: str) -> str:
    e = ext.lower()
    if e in RAW_EXTENSIONS:
        return e.upper()
    if e in JPEG_EXTENSIONS:
        return "JPG"
    if e in ("tif", "tiff"):
        return "TIF"
    return e.upper()[:4]


def format_bytes(size: int | None) -> str:
    if size is None:
        return "—"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
        value /= 1024
    return f"{size} B"


def format_shutter(exposure: float | None) -> str:
    """把快门时间（秒）格式化为 1/250 s 或 2.5 s。"""
    if not exposure or exposure <= 0:
        return "—"
    if exposure >= 1:
        return f"{exposure:.1f} s".replace(".0 s", " s")
    denom = max(1, int(round(1.0 / exposure)))
    return f"1/{denom} s"


def format_aperture(fnumber: float | None) -> str:
    if not fnumber or fnumber <= 0:
        return "—"
    text = f"{fnumber:.1f}".rstrip("0").rstrip(".")
    return f"f/{text}"


def format_focal(focal: float | None) -> str:
    if not focal or focal <= 0:
        return "—"
    text = f"{focal:.1f}".rstrip("0").rstrip(".")
    return f"{text} mm"


def format_iso(iso: int | None) -> str:
    return f"ISO {iso}" if iso else "—"


def format_dimensions(width: int | None, height: int | None) -> str:
    if not width or not height:
        return "—"
    megapixel = width * height / 1_000_000
    return f"{width} × {height}（{megapixel:.1f} MP）"


def format_camera(make: str | None, model: str | None) -> str:
    make = (make or "").strip()
    model = (model or "").strip()
    if not make and not model:
        return "—"
    if not model:
        return make
    if not make:
        return model
    # 避免 "Canon Canon EOS R5" 这样的重复
    first_make_word = make.split()[0].lower()
    if first_make_word in model.lower():
        return model
    return f"{make} {model}"


def format_taken_short(taken_at: str | None) -> str:
    """卡片第二行用的短日期：2026-12-25。"""
    if not taken_at:
        return "日期未知"
    return taken_at[:10]
