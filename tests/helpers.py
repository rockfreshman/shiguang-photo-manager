"""测试辅助：生成带 EXIF 的测试图片。"""
from __future__ import annotations

from pathlib import Path

from PIL import ExifTags, Image


def make_jpeg(
    path: str | Path,
    color=(180, 120, 70),
    taken: str | None = "2024:05:01 10:20:30",
    make: str = "Sony",
    model: str = "ILCE-7M4",
    lens: str = "FE 24-70mm F2.8 GM II",
    fnumber: float = 2.8,
    exposure: float = 1 / 250,
    iso: int = 100,
    focal: float = 50.0,
    orientation: int = 1,
    size=(1200, 800),
    exif: bool = True,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, tuple(color))
    # 画一点渐变/图形，避免纯色图片过于相似
    px = img.load()
    for x in range(0, size[0], 8):
        for y in range(0, size[1], 8):
            if (x // 8 + y // 8) % 2 == 0:
                px[x, y] = tuple(min(255, c + 35) for c in color)
    if exif:
        ex = Image.Exif()
        ex[0x010F] = make
        ex[0x0110] = model
        ex[0x0112] = orientation
        ex[0x0132] = "2024:05:01 10:20:30"
        ifd = ex.get_ifd(ExifTags.IFD.Exif)
        if taken:
            ifd[0x9003] = taken
            ifd[0x9004] = taken
        ifd[0x829A] = exposure
        ifd[0x829D] = fnumber
        ifd[0x8827] = iso
        ifd[0x920A] = focal
        ifd[0xA434] = lens
        img.save(path, "JPEG", quality=92, exif=ex.tobytes())
    else:
        img.save(path, "JPEG", quality=92)
    return path
