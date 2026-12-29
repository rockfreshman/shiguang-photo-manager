"""扫描文件夹、增量入库、缺失标记与改名/移动后的自动重连。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable, Iterator

from ..core.hashing import hash_fast
from ..core.metadata import extract_metadata
from ..core.thumbnails import thumb_key_for
from ..domain import rules
from ..domain.models import Photo, Source
from ..infra.files import (
    is_same_or_subpath,
    is_strict_subpath,
    normalize_path,
    now_str,
    path_key,
)
from .library import Library

ProgressFn = Callable[[int, int, str], None]
CancelFn = Callable[[], bool]

_SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information", "__pycache__", ".git", ".svn"}


@dataclass
class ScanResult:
    added: int = 0
    updated: int = 0
    skipped: int = 0
    missing: int = 0
    relocated: int = 0
    total: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)
    cancelled: bool = False

    def merge(self, other: "ScanResult") -> None:
        self.added += other.added
        self.updated += other.updated
        self.skipped += other.skipped
        self.missing += other.missing
        self.relocated += other.relocated
        self.total += other.total
        self.errors.extend(other.errors)
        self.cancelled = self.cancelled or other.cancelled

    def summary(self) -> str:
        parts = []
        if self.added:
            parts.append(f"新增 {self.added} 张")
        if self.updated:
            parts.append(f"更新 {self.updated} 张")
        if self.relocated:
            parts.append(f"自动重连 {self.relocated} 张")
        if self.skipped:
            parts.append(f"未变化 {self.skipped} 张")
        if self.missing:
            parts.append(f"发现缺失 {self.missing} 张")
        if self.errors:
            parts.append(f"失败 {len(self.errors)} 个文件")
        if self.cancelled:
            parts.append("扫描已取消")
        if not parts:
            return "没有发现受支持的照片"
        return "，".join(parts)


class Importer:
    def __init__(self, library: Library):
        self.lib = library

    # ---------- 扫描来源登记 ----------
    def register_folder(self, folder: str) -> tuple[Source, bool]:
        """登记要扫描的文件夹。

        返回 (source, created)。若该文件夹已被现有来源覆盖，则返回现有来源且
        created=False；若新文件夹包含已有的其他来源，抛出 ValueError。
        """
        folder = normalize_path(folder)
        if not os.path.isdir(folder):
            raise ValueError(f"文件夹不存在：{folder}")
        existing = self.lib.sources.list_all()
        for src in existing:
            if path_key(src.path) == path_key(folder):
                return src, False
        for src in existing:
            if is_strict_subpath(folder, src.path):
                return src, False
            if is_strict_subpath(src.path, folder):
                raise ValueError(
                    f"所选文件夹包含了已导入的“{src.path}”，请选择更具体的子文件夹。"
                )
        source_id = self.lib.sources.insert(folder)
        src = self.lib.sources.get(source_id)
        assert src is not None
        return src, True

    def has_sources(self) -> bool:
        return bool(self.lib.sources.list_all())

    # ---------- 文件枚举 ----------
    def _iter_files(self, root: str, cancel: CancelFn | None) -> Iterator[tuple[str, str]]:
        data_key = path_key(self.lib.paths.data_dir)
        stack = [root]
        while stack:
            if cancel is not None and cancel():
                return
            current = stack.pop()
            if path_key(current) == data_key:
                continue
            try:
                with os.scandir(current) as entries:
                    items = sorted(entries, key=lambda e: e.name.lower())
            except OSError:
                continue
            subdirs: list[str] = []
            for entry in items:
                name = entry.name
                if name.startswith(".") or name.startswith("~$"):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if name not in _SKIP_DIRS:
                            subdirs.append(entry.path)
                        continue
                    if not entry.is_file(follow_symlinks=True):
                        continue
                except OSError:
                    continue
                ext = rules.ext_of(name)
                if ext in rules.SUPPORTED_EXTENSIONS:
                    yield normalize_path(entry.path), ext
            stack.extend(reversed(subdirs))

    # ---------- 单个来源扫描 ----------
    def scan_source(
        self,
        source_id: int,
        progress: ProgressFn | None = None,
        cancel: CancelFn | None = None,
    ) -> ScanResult:
        repo = self.lib.photos
        result = ScanResult()
        src = self.lib.sources.get(source_id)
        if src is None:
            return result

        def report(cur: int, total: int, label: str) -> None:
            if progress is not None:
                progress(cur, total, label)

        report(0, 0, f"正在查找 {os.path.basename(src.path) or src.path} 中的照片…")
        found = list(self._iter_files(src.path, cancel))
        if cancel is not None and cancel():
            result.cancelled = True
            return result
        result.total = len(found)
        keep_paths = {path for path, _ in found}
        existing_by_path: dict[str, Photo] = {
            p.path: p for p in repo.list_by_source(source_id)
        }
        total = len(found)
        # 先把本次在来源中找不到的照片标为缺失（暂定），这样改名/移动后的新路径
        # 能在扫描过程中通过快速指纹找回原记录并保留标签、收藏等。
        premark_ids = [
            p.id
            for p in existing_by_path.values()
            if p.path not in keep_paths and not p.missing
        ]
        if premark_ids:
            repo.update_many(premark_ids, missing=1)
        for index, (path, ext) in enumerate(found):
            if cancel is not None and cancel():
                result.cancelled = True
                break
            filename = os.path.basename(path)
            report(index, total, filename)
            try:
                stat = os.stat(path)
                existing = existing_by_path.get(path) or repo.get_by_path(path)
                if (
                    existing is not None
                    and not existing.missing
                    and existing.size == stat.st_size
                    and existing.mtime_ns == stat.st_mtime_ns
                ):
                    # 文件未变化；只修正来源归属（例如整理后又扫描回原目录）
                    if existing.source_id != source_id:
                        repo.update(existing.id, source_id=source_id)
                    result.skipped += 1
                    continue

                meta = extract_metadata(path, ext)
                hf = hash_fast(path)
                key = thumb_key_for(stat.st_size, stat.st_mtime_ns, hf)
                fields = {
                    "path": path,
                    "source_id": source_id,
                    "filename": filename,
                    "ext": ext,
                    "size": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns,
                    "width": meta.width,
                    "height": meta.height,
                    "taken_at": meta.taken_at,
                    "camera_make": meta.camera_make,
                    "camera_model": meta.camera_model,
                    "lens": meta.lens,
                    "aperture": meta.aperture,
                    "shutter": meta.shutter,
                    "iso": meta.iso,
                    "focal_length": meta.focal_length,
                    "orientation": meta.orientation,
                    "is_raw": rules.is_raw_ext(ext),
                    "hash_fast": hf,
                    "hash_full": None,
                    "thumb_key": key,
                    "missing": 0,
                }
                if existing is not None:
                    repo.update(existing.id, **fields)
                    result.updated += 1
                else:
                    # 之前缺失的照片以新路径重新出现 → 视为改名/移动，沿用原有标签与收藏
                    candidate = repo.find_missing_by_hash(hf)
                    if candidate is not None and path_key(candidate.path) != path_key(path):
                        repo.update(candidate.id, **fields)
                        result.relocated += 1
                    else:
                        fields["added_at"] = now_str()
                        repo.insert(fields)
                        result.added += 1
            except Exception as exc:  # 单个文件失败不影响其余照片
                result.errors.append((path, f"{type(exc).__name__}: {exc}"))
        report(total, total, "")
        if not result.cancelled:
            repo.mark_missing_except(source_id, keep_paths)
            result.missing = repo.count_missing(source_id)
            self.lib.sources.touch_scan(source_id)
        elif premark_ids:
            # 扫描被取消：撤销暂定的缺失标记（已成功重连的记录保持 missing=0）
            repo.update_many(premark_ids, missing=0)
        return result

    # ---------- 全部来源 ----------
    def scan_all(
        self, progress: ProgressFn | None = None, cancel: CancelFn | None = None
    ) -> ScanResult:
        total_result = ScanResult()
        for src in self.lib.sources.list_all():
            if cancel is not None and cancel():
                total_result.cancelled = True
                break
            label_root = os.path.basename(src.path) or src.path

            def sub_progress(cur: int, total: int, label: str, _root: str = label_root) -> None:
                if progress is not None:
                    progress(cur, total, f"{_root} · {label}" if label else _root)

            result = self.scan_source(src.id, sub_progress, cancel)
            total_result.merge(result)
            if result.cancelled:
                break
        return total_result
