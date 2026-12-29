"""把任意受支持的照片（含相机 RAW）解码为已按方向校正的 RGB 图像。"""
from __future__ import annotations

import io
import logging
import threading

from PIL import Image, ImageOps

from ..domain import rules

log = logging.getLogger(__name__)

try:  # HEIC / HEIF
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover
    pass

try:
    import rawpy
except Exception:  # pragma: no cover
    rawpy = None  # type: ignore[assignment]

# libraw / rawpy 在多线程同时解码时不总是安全，RAW 解码串行化
_RAW_LOCK = threading.Lock()

_TRANSPOSE_FOR_ORIENTATION = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def raw_support_available() -> bool:
    return rawpy is not None


def apply_orientation(img: Image.Image, orientation: int) -> Image.Image:
    op = _TRANSPOSE_FOR_ORIENTATION.get(orientation or 1)
    if op is None:
        return img
    return img.transpose(op)


def _to_rgb(img: Image.Image) -> Image.Image:
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (24, 27, 34))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("RGB")


def load_standard_image(path: str, max_side: int | None = None) -> Image.Image:
    """Pillow 可解码的格式（JPEG/PNG/WebP/TIFF/HEIC…）。"""
    with Image.open(path) as img:
        if max_side and img.format in ("JPEG", "MPO"):
            try:
                img.draft("RGB", (max_side, max_side))
            except Exception:
                pass
        img.seek(0)
        oriented = ImageOps.exif_transpose(img)
        rgb = _to_rgb(oriented)
        return rgb.copy() if rgb is oriented else rgb


def load_raw_image(path: str, orientation: int = 1, min_long: int = 0) -> Image.Image:
    """用 rawpy 读取 RAW：优先使用内嵌的 JPEG 预览，必要时解码 RAW。

    min_long > 0 时，若内嵌预览的最长边小于它，则用半尺寸解码生成更清晰的图。
    """
    if rawpy is None:
        raise RuntimeError("缺少 rawpy，无法解码相机 RAW")
    with _RAW_LOCK:
        with rawpy.imread(path) as raw:
            img: Image.Image | None = None
            try:
                thumb = raw.extract_thumb()
            except Exception:
                thumb = None
            if thumb is not None:
                try:
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        with Image.open(io.BytesIO(thumb.data)) as embedded:
                            embedded.load()
                            # 内嵌预览的 EXIF 方向若表明未旋转，则按它校正
                            img = _to_rgb(ImageOps.exif_transpose(embedded))
                    else:
                        img = _to_rgb(Image.fromarray(thumb.data))
                except Exception:
                    log.debug("内嵌预览解析失败：%s", path, exc_info=True)
                    img = None
            small = img is None or (min_long and max(img.size) < min_long)
            if small:
                rgb = raw.postprocess(
                    use_camera_wb=True, half_size=True, output_bps=8, no_auto_bright=False
                )
                decoded = _to_rgb(Image.fromarray(rgb))
                if img is None or max(decoded.size) > max(img.size):
                    img = decoded
            if img is None:
                raise RuntimeError("无法从 RAW 提取图像")
            return img


def load_image(path: str, ext: str | None = None, orientation: int = 1, max_side: int | None = None, min_long: int = 0) -> Image.Image:
    ext = (ext or rules.ext_of(path)).lower()
    if rules.is_raw_ext(ext):
        return load_raw_image(path, orientation=orientation, min_long=min_long)
    return load_standard_image(path, max_side=max_side)
