"""缩略图 / 预览图生成与磁盘缓存。

缓存键只由内容特征（大小、mtime、快速指纹）决定，与路径无关，
因此改名、移动或撤销整理后无需重新生成缩略图。
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import uuid
from pathlib import Path

from PIL import Image

from ..config import AppPaths
from ..domain.models import Photo
from .imaging import load_image

log = logging.getLogger(__name__)

THUMB_MAX = 480
PREVIEW_MAX = 2048


def thumb_key_for(size: int, mtime_ns: int, hash_fast: str | None) -> str:
    raw = f"{size}|{mtime_ns}|{hash_fast or ''}".encode("ascii")
    return hashlib.sha1(raw).hexdigest()[:24]


def thumb_path(key: str, paths: AppPaths) -> Path:
    return paths.thumbs_dir / f"{key}.jpg"


def preview_path(key: str, paths: AppPaths) -> Path:
    return paths.previews_dir / f"{key}.jpg"


def _valid_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _atomic_save_jpeg(img: Image.Image, target: Path, quality: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.stem}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp")
    try:
        img.save(tmp, format="JPEG", quality=quality, optimize=True)
        os.replace(tmp, target)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _ensure(photo: Photo, target: Path, max_side: int, quality: int, is_preview: bool) -> bool:
    if not photo.thumb_key:
        return False
    if _valid_file(target):
        return True
    if not os.path.isfile(photo.path):
        return False
    try:
        if is_preview:
            img = load_image(photo.path, photo.ext, photo.orientation, min_long=1600)
        else:
            img = load_image(photo.path, photo.ext, photo.orientation, max_side=max_side, min_long=640)
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        _atomic_save_jpeg(img, target, quality)
        return True
    except Exception as exc:
        log.info("无法生成%s：%s（%s）", "预览图" if is_preview else "缩略图", photo.path, exc)
        return False


def ensure_thumbnail(photo: Photo, paths: AppPaths) -> bool:
    if not photo.thumb_key:
        return False
    return _ensure(photo, thumb_path(photo.thumb_key, paths), THUMB_MAX, 84, is_preview=False)


def ensure_preview(photo: Photo, paths: AppPaths) -> bool:
    if not photo.thumb_key:
        return False
    return _ensure(photo, preview_path(photo.thumb_key, paths), PREVIEW_MAX, 90, is_preview=True)


def cache_stats(paths: AppPaths) -> tuple[int, int]:
    """返回 (缩略图+预览图数量, 占用字节数)。"""
    count = 0
    total = 0
    for folder in (paths.thumbs_dir, paths.previews_dir):
        try:
            for entry in os.scandir(folder):
                if entry.is_file():
                    count += 1
                    total += entry.stat().st_size
        except OSError:
            pass
    return count, total


def clear_cache(paths: AppPaths) -> int:
    """删除磁盘上的缩略图与预览图缓存，返回删除文件数。"""
    removed = 0
    for folder in (paths.thumbs_dir, paths.previews_dir):
        try:
            for entry in os.scandir(folder):
                if entry.is_file() and entry.name.endswith((".jpg", ".tmp")):
                    try:
                        os.remove(entry.path)
                        removed += 1
                    except OSError:
                        pass
        except OSError:
            pass
    return removed
