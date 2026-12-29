"""维护用例：重复检测、移出照片库、丢失文件重新定位。"""
from __future__ import annotations

import logging
import os
from collections import defaultdict
from typing import Callable, Iterable

from ..core.hashing import hash_fast, hash_full
from ..core.metadata import extract_metadata
from ..core.thumbnails import thumb_key_for
from ..domain import rules
from ..domain.models import DuplicateGroup, Photo
from ..infra.files import (
    containing_root,
    is_same_or_subpath,
    normalize_path,
    path_key,
)
from .library import Library

log = logging.getLogger(__name__)


class Maintenance:
    def __init__(self, library: Library):
        self.lib = library
        self.photos = library.photos

    # ---------- 移出照片库（只删记录，不动磁盘文件） ----------
    def remove_from_library(self, photo_ids: Iterable[int]) -> int:
        return self.photos.delete(photo_ids)

    # ---------- 重复照片（内容完全一致） ----------
    def find_duplicates(
        self,
        progress: Callable[[int, int, str], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> list[DuplicateGroup]:
        photos = self.photos.list_all(include_missing=False)
        by_size: dict[int, list[Photo]] = defaultdict(list)
        for p in photos:
            by_size[p.size].append(p)
        candidates = [p for group in by_size.values() if len(group) > 1 for p in group]
        total = len(candidates)
        done = 0
        for p in candidates:
            if cancel is not None and cancel():
                return []
            if p.hash_full is None:
                try:
                    digest = hash_full(p.path, cancel=cancel)
                except OSError as exc:
                    log.info("无法读取 %s：%s", p.path, exc)
                    digest = None
                if digest is None:
                    if cancel is not None and cancel():
                        return []
                    done += 1
                    if progress is not None:
                        progress(done, total, p.filename)
                    continue
                try:
                    self.photos.update(p.id, hash_full=digest)
                    p.hash_full = digest
                except Exception:
                    log.exception("保存完整哈希失败")
            if progress is not None:
                progress(done, total, p.filename)
            done += 1
        if progress is not None:
            progress(total, total, "")

        groups: dict[tuple[int, str], list[Photo]] = defaultdict(list)
        for p in candidates:
            if p.hash_full:
                groups[(p.size, p.hash_full)].append(p)
        duplicates: list[DuplicateGroup] = []
        for (size, digest), members in groups.items():
            if len(members) < 2:
                continue
            # 推荐保留：评分高 → 收藏 → 拍摄时间早 → 入库早
            members.sort(
                key=lambda p: (-p.rating, -int(p.favorite), p.taken_at or "", p.id)
            )
            duplicates.append(DuplicateGroup(size=size, hash_full=digest, photos=members))
        duplicates.sort(key=lambda g: (-g.size * (len(g.photos) - 1), g.photos[0].id))
        return duplicates

    # ---------- 丢失文件重连 ----------
    def _location_source_id(self, new_path: str) -> int | None:
        roots = [s.path for s in self.lib.sources.list_all()]
        root = containing_root(new_path, roots)
        if root is None:
            return None
        for s in self.lib.sources.list_all():
            if s.path == root:
                return s.id
        return None

    def relink_photo(self, photo_id: int, new_path: str) -> Photo:
        new_path = normalize_path(new_path)
        if not os.path.isfile(new_path):
            raise ValueError("所选文件不存在")
        ext = rules.ext_of(new_path)
        if ext not in rules.SUPPORTED_EXTENSIONS:
            raise ValueError(f"不支持的文件格式：.{ext}")
        existing = self.photos.get_by_path(new_path)
        if existing is not None and existing.id != photo_id:
            raise ValueError("该文件已在照片库中，无需重新定位")
        stat = os.stat(new_path)
        meta = extract_metadata(new_path, ext)
        hf = hash_fast(new_path)
        key = thumb_key_for(stat.st_size, stat.st_mtime_ns, hf)
        self.photos.update(
            photo_id,
            path=new_path,
            source_id=self._location_source_id(new_path),
            filename=os.path.basename(new_path),
            ext=ext,
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            width=meta.width,
            height=meta.height,
            taken_at=meta.taken_at,
            camera_make=meta.camera_make,
            camera_model=meta.camera_model,
            lens=meta.lens,
            aperture=meta.aperture,
            shutter=meta.shutter,
            iso=meta.iso,
            focal_length=meta.focal_length,
            orientation=meta.orientation,
            is_raw=rules.is_raw_ext(ext),
            hash_fast=hf,
            hash_full=None,
            thumb_key=key,
            missing=0,
        )
        updated = self.photos.get(photo_id)
        assert updated is not None
        return updated

    def relink_folder(
        self,
        missing_photo_id: int,
        new_root: str,
        progress: Callable[[int, int, str], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> tuple[int, list[str]]:
        """在丢失照片所在目录树下尝试恢复。"""
        photo = self.photos.get(missing_photo_id)
        if photo is None or not photo.missing:
            return 0, []
        recovered, errors = self._relink_many([photo], new_root, progress, cancel)
        return recovered, errors

    def _relink_many(
        self,
        photos: list[Photo],
        new_root: str,
        progress: Callable[[int, int, str], None] | None,
        cancel: Callable[[], bool] | None,
    ) -> tuple[int, list[str]]:
        new_root = normalize_path(new_root)
        sources = {s.id: s for s in self.lib.sources.list_all()}
        recovered = 0
        errors: list[str] = []
        total = len(photos)
        for index, photo in enumerate(photos):
            if cancel is not None and cancel():
                break
            if progress is not None:
                progress(index, total, photo.filename)
            target: str | None = None
            src = sources.get(photo.source_id) if photo.source_id else None
            if src is not None and is_same_or_subpath(photo.path, src.path):
                rel = os.path.relpath(photo.path, src.path)
                if not rel.startswith(".."):
                    candidate = os.path.join(new_root, rel)
                    if os.path.isfile(candidate):
                        target = candidate
            if target is None:
                candidate = os.path.join(new_root, photo.filename)
                if os.path.isfile(candidate):
                    target = candidate
            if target is None:
                errors.append(f"{photo.filename}：新位置未找到文件")
                continue
            try:
                self.relink_photo(photo.id, target)
                recovered += 1
            except Exception as exc:
                errors.append(f"{photo.filename}：{exc}")
        if progress is not None:
            progress(total, total, "")
        return recovered, errors

    def relink_missing_folder(
        self,
        new_root: str,
        source_id: int | None = None,
        progress: Callable[[int, int, str], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> tuple[int, list[str]]:
        """一次性重新定位某个来源（或全部来源）下的缺失照片到新文件夹。"""
        if not os.path.isdir(new_root):
            raise ValueError("所选文件夹不存在")
        missing = [p for p in self.photos.list_all() if p.missing]
        if source_id is not None:
            missing = [p for p in missing if p.source_id == source_id]
        return self._relink_many(missing, new_root, progress, cancel)
