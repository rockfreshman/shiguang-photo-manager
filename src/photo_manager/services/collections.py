"""收藏、评分、书籍（相册，可编辑封面）与标签用例。"""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Iterable

from PIL import Image

from ..core.imaging import load_standard_image
from ..domain.models import Album, Tag
from ..infra.files import normalize_path
from ..infra.repositories import TAG_PALETTE
from .library import Library

COVER_MODES = frozenset({"auto", "photo", "custom"})
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class Collections:
    def __init__(self, library: Library):
        self.lib = library
        self.repo = library.collections_repo
        self.photos = library.photos

    # ---------- 收藏 / 评分 ----------
    def set_favorite(self, photo_ids: Iterable[int], value: bool) -> None:
        self.photos.update_many(photo_ids, favorite=1 if value else 0)

    def set_rating(self, photo_ids: Iterable[int], rating: int) -> None:
        rating = max(0, min(5, int(rating)))
        self.photos.update_many(photo_ids, rating=rating)

    # ---------- 书籍（相册） ----------
    def create_album(self, name: str) -> Album:
        return self.repo.create_album(name)

    def rename_album(self, album_id: int, name: str) -> None:
        self.repo.rename_album(album_id, name)

    def delete_album(self, album_id: int) -> None:
        album = self.repo.get_album(album_id)
        self.repo.delete_album(album_id)
        # 删除书籍时一并清掉它自己的自定义封面副本（位于应用数据目录，不动任何照片）
        if album is not None and album.cover_image_path:
            self._remove_cover_file(album.cover_image_path)

    def add_to_album(self, album_id: int, photo_ids: Iterable[int]) -> int:
        return self.repo.add_to_album(album_id, photo_ids)

    def remove_from_album(self, album_id: int, photo_ids: Iterable[int]) -> int:
        return self.repo.remove_from_album(album_id, photo_ids)

    def albums_for_photo(self, photo_id: int) -> list[Album]:
        return self.repo.albums_for_photo(photo_id)

    def photos_in_album(self, album_id: int):
        """书中照片（只读查询，用于封面候选与取景）。"""
        return self.repo.list_album_photos(album_id)

    # ---------- 书籍封面：用户完全手动选择/上传/取景 ----------
    def covers_dir(self) -> Path:
        return self.lib.paths.data_dir / "covers"

    def _is_managed_cover(self, path: str) -> bool:
        try:
            target = Path(normalize_path(path)).resolve()
            root = self.covers_dir().resolve()
            return target.is_relative_to(root)
        except Exception:
            return False

    def _remove_cover_file(self, path: str) -> None:
        if not path or not self._is_managed_cover(path):
            return
        try:
            Path(normalize_path(path)).unlink(missing_ok=True)
        except OSError:
            pass

    def _store_cover_image(self, album_id: int, source_path: str) -> str:
        """把用户上传的封面规范化为库内 JPEG 副本，原始图片保持不动。"""
        src = Path(source_path)
        if not src.is_file():
            raise ValueError("封面图片不存在")
        try:
            img = load_standard_image(str(src), max_side=2400)
        except Exception as exc:
            raise ValueError(f"无法把这张图片读作封面：{src.name}") from exc
        if max(img.size) > 2400:
            img.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
        covers = self.covers_dir()
        covers.mkdir(parents=True, exist_ok=True)
        target = covers / f"book_{int(album_id)}_{uuid.uuid4().hex[:10]}.jpg"
        tmp = covers / f".{target.stem}.{uuid.uuid4().hex[:6]}.tmp"
        try:
            img.save(tmp, format="JPEG", quality=92, optimize=True)
            os.replace(tmp, target)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        return str(target)

    def apply_book_cover(
        self,
        album_id: int,
        *,
        mode: str,
        photo_id: int | None = None,
        custom_source: str | None = None,
        existing_path: str | None = None,
        focus_x: float = 0.5,
        focus_y: float = 0.5,
        zoom: float = 1.0,
        spine_color: str = "#C4532D",
    ) -> Album:
        """保存用户编辑的封面。

        - mode='auto'：自动取书内第一张照片（换序/移出后自动跟随）
        - mode='photo'：指定书内某张照片作为封面
        - mode='custom'：使用用户上传的图片（custom_source 为新选图片；否则沿用已有副本）
        取景 focus/zoom 与书脊颜色一起保存；不涉及任何自动分类或自动选图。
        """
        album = self.repo.get_album(album_id)
        if album is None:
            raise ValueError("这本书已不存在")
        mode = str(mode)
        if mode not in COVER_MODES:
            raise ValueError("未知的封面来源")
        if not HEX_COLOR.match(spine_color or ""):
            raise ValueError("书脊颜色格式无效")
        fx = max(0.0, min(1.0, float(focus_x)))
        fy = max(0.0, min(1.0, float(focus_y)))
        zm = max(1.0, min(3.0, float(zoom)))
        chosen_photo: int | None = None
        stored_path: str | None = None
        new_file_created = False

        if mode == "photo":
            if photo_id is None or not self.repo.album_has_photo(album_id, int(photo_id)):
                raise ValueError("所选照片不在当前书籍中")
            chosen_photo = int(photo_id)
            photo = self.photos.get(chosen_photo)
            if photo is None or photo.missing:
                raise ValueError("所选照片已不可用，请换一张")
        elif mode == "custom":
            if custom_source:
                stored_path = self._store_cover_image(album_id, custom_source)
                new_file_created = True
            elif existing_path and os.path.isfile(existing_path):
                stored_path = existing_path
            elif album.cover_image_path and os.path.isfile(album.cover_image_path):
                stored_path = album.cover_image_path
            else:
                raise ValueError("请选择一张图片作为封面")

        old_path = album.cover_image_path
        fields = {
            "cover_mode": mode,
            "cover_photo_id": chosen_photo,
            "cover_image_path": stored_path,
            "cover_focus_x": fx,
            "cover_focus_y": fy,
            "cover_zoom": zm,
            "spine_color": spine_color.upper(),
        }
        try:
            self.repo.update_album_cover(album_id, fields)
        except Exception:
            if new_file_created and stored_path:
                self._remove_cover_file(stored_path)
            raise
        if old_path and old_path != stored_path:
            self._remove_cover_file(old_path)
        updated = self.repo.get_album(album_id)
        assert updated is not None
        return updated

    # ---------- 标签 ----------
    def create_tag(self, name: str, color: str | None = None) -> Tag:
        return self.repo.create_tag(name, color)

    def rename_tag(self, tag_id: int, name: str) -> None:
        self.repo.rename_tag(tag_id, name)

    def delete_tag(self, tag_id: int) -> None:
        self.repo.delete_tag(tag_id)

    def add_tags(self, photo_ids: Iterable[int], tag_ids: Iterable[int]) -> int:
        return self.repo.add_tags(photo_ids, tag_ids)

    def remove_tags(self, photo_ids: Iterable[int], tag_ids: Iterable[int]) -> int:
        return self.repo.remove_tags(photo_ids, tag_ids)

    def tags_for_photo(self, photo_id: int) -> list[Tag]:
        return self.repo.tags_for_photo(photo_id)

    def color_for_new_tag(self) -> str:
        return TAG_PALETTE[len(self.repo.list_tags()) % len(TAG_PALETTE)]
