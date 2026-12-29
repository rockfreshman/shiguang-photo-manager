"""整理照片：按日期分文件夹 / 重命名。先预览，再移动，可撤销。"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
from datetime import datetime
from typing import Callable, Iterable

from ..domain import rules
from ..domain.models import (
    OrganizeOptions,
    OrganizePlan,
    OrganizeResult,
    Photo,
    PlanItem,
    UndoResult,
)
from ..infra.files import containing_root, normalize_path, path_key
from .library import Library

log = logging.getLogger(__name__)

INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
TOKEN_RE = re.compile(r"\{(\w+)\}")
MAX_STEM_LEN = 120


def sanitize_component(text: str) -> str:
    cleaned = INVALID_CHARS.sub("_", text)
    cleaned = cleaned.strip().rstrip(". ")
    if len(cleaned) > MAX_STEM_LEN:
        cleaned = cleaned[:MAX_STEM_LEN].rstrip(". ")
    return cleaned


def _photo_datetime(photo: Photo) -> datetime:
    if photo.taken_at:
        try:
            return datetime.strptime(photo.taken_at[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(photo.mtime_ns / 1_000_000_000)
    except Exception:
        return datetime.now()


class Organizer:
    def __init__(self, library: Library):
        self.lib = library
        self.photos = library.photos
        self.ops = library.operations

    # ---------- 生成预览计划（不做任何文件修改） ----------
    def build_plan(self, photo_ids: Iterable[int], options: OrganizeOptions) -> OrganizePlan:
        root = normalize_path(options.root) if options.root.strip() else ""
        photos = self.photos.get_many(photo_ids)
        plan = OrganizePlan()
        if not root:
            for p in photos:
                plan.items.append(PlanItem(p.id, p.path, "", "conflict", "未选择目标文件夹"))
            return plan

        used: set[str] = set()
        for photo in photos:
            old_path = photo.path
            dt = _photo_datetime(photo)
            if options.folder_scheme == "ym":
                parts = [dt.strftime("%Y"), dt.strftime("%m")]
            elif options.folder_scheme == "ymd":
                parts = [dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d")]
            elif options.folder_scheme == "date":
                parts = [dt.strftime("%Y-%m-%d")]
            else:
                parts = []
            stem_original = os.path.splitext(os.path.basename(old_path))[0]
            ext = os.path.splitext(old_path)[1].lstrip(".") or photo.ext
            tokens = {
                "date": dt.strftime("%Y-%m-%d"),
                "time": dt.strftime("%H%M%S"),
                "name": stem_original,
                "camera": photo.camera_model or photo.camera_make or "camera",
            }
            raw_stem = TOKEN_RE.sub(lambda m: tokens.get(m.group(1).lower(), ""), options.pattern or "")
            stem = sanitize_component(raw_stem) or sanitize_component(stem_original) or "photo"
            folder = os.path.join(root, *parts) if parts else root

            if photo.missing or not os.path.isfile(old_path):
                plan.items.append(PlanItem(photo.id, old_path, "", "conflict", "原文件缺失"))
                continue

            candidate = os.path.join(folder, f"{stem}.{ext}")
            try:
                if path_key(candidate) == path_key(old_path):
                    used.add(path_key(candidate))
                    plan.items.append(PlanItem(photo.id, old_path, candidate, "keep", "已在目标位置"))
                    continue
                counter = 1
                final = candidate
                while True:
                    key = path_key(final)
                    taken = key in used or (os.path.exists(final) and path_key(final) != path_key(old_path))
                    if not taken:
                        break
                    counter += 1
                    if counter > 5000:
                        final = ""
                        break
                    final = os.path.join(folder, f"{stem}_{counter}.{ext}")
                if not final:
                    plan.items.append(PlanItem(photo.id, old_path, "", "conflict", "同名文件过多"))
                    continue
                used.add(path_key(final))
                plan.items.append(PlanItem(photo.id, old_path, final, "move", ""))
            except Exception as exc:
                plan.items.append(PlanItem(photo.id, old_path, "", "conflict", str(exc)))
        return plan

    # ---------- 执行计划 ----------
    def _location_fields(self, path: str) -> dict[str, object]:
        sources = self.lib.sources.list_all()
        root = containing_root(path, [s.path for s in sources])
        source_id = None
        if root is not None:
            for s in sources:
                if s.path == root:
                    source_id = s.id
                    break
        return {"source_id": source_id, "filename": os.path.basename(path)}

    def execute_plan(
        self,
        plan: OrganizePlan,
        progress: Callable[[int, int, str], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> OrganizeResult:
        result = OrganizeResult()
        entries: list[dict[str, object]] = []
        moves = plan.moves
        total = len(moves)
        for index, item in enumerate(moves):
            if cancel is not None and cancel():
                result.cancelled = True
                break
            if progress is not None:
                progress(index, total, os.path.basename(item.new_path))
            try:
                if not os.path.isfile(item.old_path):
                    raise FileNotFoundError("源文件不存在")
                if os.path.exists(item.new_path) and path_key(item.new_path) != path_key(item.old_path):
                    raise FileExistsError("目标位置已存在同名文件")
                os.makedirs(os.path.dirname(item.new_path), exist_ok=True)
                shutil.move(item.old_path, item.new_path)
                try:
                    fields = self._location_fields(item.new_path)
                    self.photos.update(item.photo_id, path=item.new_path, **fields)
                except Exception:
                    # 数据库更新失败时尽量把文件移回，避免库与磁盘不一致
                    try:
                        shutil.move(item.new_path, item.old_path)
                    except Exception:
                        log.exception("回滚移动失败：%s", item.new_path)
                    raise
                entries.append(
                    {"photo_id": item.photo_id, "old_path": item.old_path, "new_path": item.new_path}
                )
                result.moved += 1
            except Exception as exc:
                result.failed.append((item.old_path, str(exc)))
        if progress is not None:
            progress(total, total, "")
        if entries:
            result.operation_id = self.ops.insert(
                "organize", f"整理 {len(entries)} 张照片", entries
            )
        return result

    # ---------- 撤销 ----------
    def latest_undo_info(self) -> dict | None:
        return self.ops.latest_undoable("organize")

    def undo_last(
        self,
        progress: Callable[[int, int, str], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> UndoResult:
        op = self.ops.latest_undoable("organize")
        if op is None:
            return UndoResult(nothing_to_undo=True)
        entries: list[dict] = list(op["payload"])
        result = UndoResult(description=op["description"])
        leftover: list[dict] = []
        work = list(reversed(entries))
        total = len(work)
        for index, entry in enumerate(work):
            if cancel is not None and cancel():
                leftover.extend(work[index:])
                result.failed.append(("", "撤销已取消"))
                break
            if progress is not None:
                progress(index, total, os.path.basename(str(entry.get("old_path", ""))))
            new_path = str(entry["new_path"])
            old_path = str(entry["old_path"])
            photo_id = int(entry["photo_id"])
            photo = self.photos.get(photo_id)
            try:
                if photo is not None and path_key(photo.path) != path_key(new_path):
                    raise ValueError("照片已在别处，未执行撤销")
                if not os.path.isfile(new_path):
                    raise FileNotFoundError("新位置找不到文件")
                if os.path.exists(old_path) and path_key(old_path) != path_key(new_path):
                    raise FileExistsError("原位置已被其他文件占用")
                os.makedirs(os.path.dirname(old_path), exist_ok=True)
                shutil.move(new_path, old_path)
                try:
                    if photo is not None:
                        self.photos.update(photo_id, path=old_path, **self._location_fields(old_path))
                except Exception:
                    try:
                        shutil.move(old_path, new_path)
                    except Exception:
                        log.exception("回滚撤销失败：%s", old_path)
                    raise
                result.restored += 1
            except Exception as exc:
                result.failed.append((old_path, str(exc)))
                leftover.append(entry)
        if progress is not None:
            progress(total, total, "")
        remaining = list(reversed(leftover))
        self.ops.update_payload(int(op["id"]), remaining, undone=not remaining)
        return result
