"""读取照片元数据：JPEG/PNG/HEIC 等走 Pillow，相机 RAW 走 exifread + rawpy。

任何字段读取失败都只会让该字段留空，不影响照片入库；
拍摄时间缺失时由文件修改时间兜底。
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from PIL import ExifTags, Image

from ..domain import rules
from ..domain.models import PhotoMetadata

try:  # HEIC / HEIF 支持（可选）
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover - 可选依赖
    pillow_heif = None  # type: ignore[assignment]


# ---------- 小工具 ----------

def _clean(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    text = str(value).replace("\x00", "").strip()
    return text or None


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if hasattr(value, "numerator") and hasattr(value, "denominator"):
            den = float(value.denominator)
            return float(value.numerator) / den if den else None
        if hasattr(value, "num") and hasattr(value, "den"):
            den = float(value.den) if not callable(value.den) else float(value.den())
            return float(value.num) / den if den else None
        if isinstance(value, (tuple, list)) and len(value) == 2:
            den = float(value[1])
            return float(value[0]) / den if den else None
        if isinstance(value, str):
            text = value.strip().lower().replace("f/", "").replace("mm", "").replace("s", "").strip()
            if "/" in text and " " not in text:
                a, b = text.split("/", 1)
                den = float(b)
                return float(a) / den if den else None
            return float(text)
        result = float(value)
        return result if result == result else None  # 排除 NaN
    except Exception:
        return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        if isinstance(value, (tuple, list)):
            value = value[0] if value else None
        if isinstance(value, str):
            import re
            match = re.search(r"\d+", value)
            return int(match.group()) if match else None
        if hasattr(value, "num"):
            return int(float(value.num) / float(value.den)) if float(value.den) else None
        return int(float(value))
    except Exception:
        return None


def _parse_datetime(value: Any) -> str | None:
    text = _clean(value)
    if not text:
        return None
    text = text.replace("T", " ").strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(text[:len(datetime(2000, 1, 1, 0, 0, 0).strftime(fmt))], fmt)
            # 排除 0000:00:00 之类的无效日期
            if 1900 <= dt.year <= datetime.now().year + 2:
                return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def _normalize_orientation(value: Any) -> int:
    try:
        number = int(value)
        return number if 1 <= number <= 8 else 1
    except Exception:
        return 1


def _mtime_fallback(path: str) -> str:
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _oriented_dims(width: int | None, height: int | None, orientation: int) -> tuple[int | None, int | None]:
    if not width or not height:
        return width, height
    if orientation in (5, 6, 7, 8):
        return height, width
    return width, height


# ---------- Pillow EXIF ----------

def _exif_value(ifd0: dict, exif_ifd: dict, tag: int) -> Any:
    value = exif_ifd.get(tag)
    if value is None:
        value = ifd0.get(tag)
    return value


def _from_pillow_maps(ifd0: dict, exif_ifd: dict, width: int | None, height: int | None) -> PhotoMetadata:
    orientation = _normalize_orientation(_exif_value(ifd0, exif_ifd, 0x0112))
    meta = PhotoMetadata(orientation=orientation)

    exposure = _to_float(_exif_value(ifd0, exif_ifd, 0x829A))
    if exposure is None:
        apex = _to_float(_exif_value(ifd0, exif_ifd, 0x9201))
        if apex is not None:
            exposure = 1.0 / (2.0 ** apex)
    if exposure is not None:
        meta.shutter = rules.format_shutter(exposure)
    meta.aperture = _to_float(_exif_value(ifd0, exif_ifd, 0x829D))
    if meta.aperture is None:
        apex = _to_float(_exif_value(ifd0, exif_ifd, 0x9202))
        if apex is not None:
            meta.aperture = 2.0 ** (apex / 2.0)
    meta.iso = _to_int(_exif_value(ifd0, exif_ifd, 0x8827))
    meta.focal_length = _to_float(_exif_value(ifd0, exif_ifd, 0x920A))
    meta.lens = _clean(_exif_value(ifd0, exif_ifd, 0xA434))
    meta.camera_make = _clean(_exif_value(ifd0, exif_ifd, 0x010F))
    meta.camera_model = _clean(_exif_value(ifd0, exif_ifd, 0x0110))

    taken = None
    for tag in (0x9003, 0x9004, 0x0132):
        taken = _parse_datetime(_exif_value(ifd0, exif_ifd, tag))
        if taken:
            break
    meta.taken_at = taken

    w = _to_int(_exif_value(ifd0, exif_ifd, 0xA002)) or width
    h = _to_int(_exif_value(ifd0, exif_ifd, 0xA003)) or height
    # 标准图片以解码得到的实际尺寸为准（更可靠）
    if width and height:
        w, h = width, height
    meta.width, meta.height = _oriented_dims(w, h, orientation)
    return meta


def _extract_image_metadata(path: str) -> PhotoMetadata:
    with Image.open(path) as img:
        width, height = img.size
        meta = PhotoMetadata()
        try:
            exif = img.getexif()
            ifd0 = dict(exif)
            try:
                exif_ifd = dict(exif.get_ifd(ExifTags.IFD.Exif))
            except Exception:
                exif_ifd = {}
            meta = _from_pillow_maps(ifd0, exif_ifd, width, height)
        finally:
            if not meta.width or not meta.height:
                orientation = meta.orientation or 1
                meta.width, meta.height = _oriented_dims(width, height, orientation)
        return meta


# ---------- exifread（RAW 与通用兜底） ----------

def _from_exifread_tags(tags: dict) -> PhotoMetadata:
    def get(*names: str) -> Any:
        for name in names:
            tag = tags.get(name)
            if tag is not None:
                return tag.values[0] if getattr(tag, "values", None) else tag
        return None

    def get_text(*names: str) -> str | None:
        for name in names:
            tag = tags.get(name)
            if tag is not None:
                text = _clean(str(tag))
                if text:
                    return text
        return None

    meta = PhotoMetadata()
    meta.orientation = _normalize_orientation(get("Image Orientation"))
    meta.camera_make = get_text("Image Make")
    meta.camera_model = get_text("Image Model")
    meta.lens = get_text("EXIF LensModel", "MakerNote LensType", "EXIF LensInfo")

    exposure = _to_float(get("EXIF ExposureTime"))
    if exposure is None:
        apex = _to_float(get("EXIF ShutterSpeedValue"))
        if apex is not None:
            exposure = 1.0 / (2.0 ** apex)
    if exposure is not None:
        meta.shutter = rules.format_shutter(exposure)
    meta.aperture = _to_float(get("EXIF FNumber"))
    if meta.aperture is None:
        apex = _to_float(get("EXIF ApertureValue"))
        if apex is not None:
            meta.aperture = 2.0 ** (apex / 2.0)
    meta.iso = _to_int(get("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity", "EXIF StandardOutputSensitivity"))
    meta.focal_length = _to_float(get("EXIF FocalLength"))

    for name in ("EXIF DateTimeOriginal", "EXIF DateTimeDigitized", "Image DateTime"):
        meta.taken_at = _parse_datetime(get(name))
        if meta.taken_at:
            break

    width = _to_int(get("EXIF ExifImageWidth")) or _to_int(get("Image ImageWidth"))
    height = _to_int(get("EXIF ExifImageLength")) or _to_int(get("Image ImageLength"))
    meta.width, meta.height = _oriented_dims(width, height, meta.orientation)
    return meta


def _extract_with_exifread(path: str) -> PhotoMetadata:
    try:
        import exifread
    except Exception:
        return PhotoMetadata()
    try:
        with open(path, "rb") as handle:
            tags = exifread.process_file(handle, details=False, strict=False)
        return _from_exifread_tags(tags) if tags else PhotoMetadata()
    except Exception:
        return PhotoMetadata()


def _extract_with_pillow_raw(path: str) -> PhotoMetadata:
    """部分 TIFF 结构的 RAW（CR2/NEF/ARW/DNG 等）也能被 Pillow 解析 EXIF。"""
    try:
        exif = Image.Exif()
        with open(path, "rb") as handle:
            exif.load(handle)
        ifd0 = dict(exif)
        try:
            exif_ifd = dict(exif.get_ifd(ExifTags.IFD.Exif))
        except Exception:
            exif_ifd = {}
        if not ifd0 and not exif_ifd:
            return PhotoMetadata()
        return _from_pillow_maps(ifd0, exif_ifd, None, None)
    except Exception:
        return PhotoMetadata()


def _merge(base: PhotoMetadata, extra: PhotoMetadata) -> PhotoMetadata:
    for name in base.__dataclass_fields__:  # type: ignore[attr-defined]
        value = getattr(base, name)
        if value in (None, 0, "", 1) and name != "orientation":
            other = getattr(extra, name)
            if other not in (None, 0, ""):
                setattr(base, name, other)
    return base


# ---------- RAW ----------

def _raw_dimensions(path: str) -> tuple[int | None, int | None, str | None, str | None]:
    try:
        import rawpy
    except Exception:
        return None, None, None, None
    try:
        with rawpy.imread(path) as raw:
            sizes = raw.sizes
            return int(sizes.width), int(sizes.height), _clean(raw.camera_manufacturer), _clean(raw.camera_model)
    except Exception:
        return None, None, None, None


def _extract_raw_metadata(path: str) -> PhotoMetadata:
    # exifread 对绝大多数 RAW 的 EXIF 支持最好
    meta = _extract_with_exifread(path)
    # 尽量补齐缺失字段
    if not (meta.taken_at and meta.width and meta.lens and meta.aperture):
        pillow_meta = _extract_with_pillow_raw(path)
        pill_fallback = PhotoMetadata(
            taken_at=pillow_meta.taken_at, camera_make=pillow_meta.camera_make,
            camera_model=pillow_meta.camera_model,
        )
        meta = _merge(meta, pill_fallback)
    w, h, make, model = _raw_dimensions(path)
    if w and h:
        meta.width, meta.height = _oriented_dims(w, h, meta.orientation)
    if not meta.camera_make and make:
        meta.camera_make = make
    if not meta.camera_model and model:
        meta.camera_model = model
    return meta


# ---------- 对外入口 ----------

def extract_metadata(path: str, ext: str | None = None) -> PhotoMetadata:
    """读取照片元数据；保证返回对象，拍摄时间缺失时用修改时间兜底。"""
    ext = (ext or rules.ext_of(path)).lower()
    meta = PhotoMetadata()
    try:
        if rules.is_raw_ext(ext):
            meta = _extract_raw_metadata(path)
        else:
            meta = _extract_image_metadata(path)
            # Pillow 读不到 EXIF 时再试一次 exifread（例如某些特殊 JPEG）
            if not meta.taken_at:
                extra = _extract_with_exifread(path)
                meta = _merge(meta, extra)
    except Exception:
        try:
            meta = _extract_with_exifread(path) if rules.is_raw_ext(ext) else PhotoMetadata()
        except Exception:
            meta = PhotoMetadata()
    if not meta.taken_at:
        meta.taken_at = _mtime_fallback(path)
    if not meta.width or not meta.height:
        # 没有尺寸信息时再次尝试解码标准图片
        if not rules.is_raw_ext(ext):
            try:
                with Image.open(path) as img:
                    w, h = img.size
                    meta.width, meta.height = _oriented_dims(w, h, meta.orientation)
            except Exception:
                pass
    return meta
