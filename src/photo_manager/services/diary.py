"""书内日记用例：每本书可写多篇带日期的日记，正文为富文本 HTML。"""
from __future__ import annotations

import re
from datetime import datetime

from ..domain.models import DiaryEntry
from ..infra.files import now_str
from .library import Library

PHOTO_REF = re.compile(r"photo:(\d+)")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def photo_ids_in_html(html: str) -> list[int]:
    """按出现顺序返回正文引用到的照片 id（去重）。"""
    seen: set[int] = set()
    ordered: list[int] = []
    for match in PHOTO_REF.finditer(html or ""):
        pid = int(match.group(1))
        if pid not in seen:
            seen.add(pid)
            ordered.append(pid)
    return ordered


def normalize_entry_date(value: str) -> str:
    value = (value or "").strip()
    if not DATE_RE.match(value):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("请输入真实存在的日期") from exc
    return value


class DiaryService:
    def __init__(self, library: Library):
        self.lib = library
        self.repo = library.diary

    def entries(self, album_id: int) -> list[DiaryEntry]:
        return self.repo.list_entries(album_id)

    def entry_count(self, album_id: int) -> int:
        return self.repo.count(album_id)

    def get_entry(self, entry_id: int) -> DiaryEntry | None:
        return self.repo.get(entry_id)

    @staticmethod
    def display_title(entry: DiaryEntry) -> str:
        title = (entry.title or "").strip()
        if title:
            return title
        try:
            dt = datetime.strptime(entry.entry_date, "%Y-%m-%d")
            return f"{dt.year}年{dt.month}月{dt.day}日"
        except ValueError:
            return entry.entry_date or "未命名 Life Journey"

    @staticmethod
    def excerpt(entry: DiaryEntry, limit: int = 72) -> str:
        text = re.sub(r"\s+", " ", entry.plain_text or "").strip()
        if not text:
            return "（这一页以照片为主，没有文字）" if photo_ids_in_html(entry.content_html) else ""
        return text if len(text) <= limit else text[: limit - 1] + "…"

    def _validated(self, album_id: int, entry_date: str, title: str,
                   content_html: str, plain_text: str) -> tuple[str, str, str, str, list[int]]:
        album = self.lib.collections_repo.get_album(album_id)
        if album is None:
            raise ValueError("这本书已不存在")
        date_value = normalize_entry_date(entry_date)
        title_value = (title or "").strip()
        html = content_html or ""
        plain = (plain_text or "").strip()
        ref_ids = photo_ids_in_html(html)
        if not plain and not ref_ids:
            raise ValueError("Life Journey 还是空的：写几句话，或插入一张照片再保存。")
        # 只把仍存在于照片库里的照片加入书籍（已删照片的旧引用不会导致外键错误）
        valid_ids = [pid for pid in ref_ids if self.lib.photos.get(pid) is not None]
        return date_value, title_value, html, plain, valid_ids

    def create_entry(self, album_id: int, entry_date: str, title: str,
                     content_html: str, plain_text: str) -> DiaryEntry:
        date_value, title_value, html, plain, valid_ids = self._validated(
            album_id, entry_date, title, content_html, plain_text
        )
        entry_id = self.repo.insert(
            album_id, date_value, title_value, html, plain,
            valid_ids[0] if valid_ids else None,
        )
        # 用户在日记里主动插入的照片，同时收进这本书（手动行为，不是自动分类）
        if valid_ids:
            self.lib.collections_repo.add_to_album(album_id, valid_ids)
        entry = self.repo.get(entry_id)
        assert entry is not None
        return entry

    def update_entry(self, entry_id: int, entry_date: str, title: str,
                     content_html: str, plain_text: str) -> DiaryEntry:
        existing = self.repo.get(entry_id)
        if existing is None:
            raise ValueError("这篇 Life Journey 已不存在")
        date_value, title_value, html, plain, valid_ids = self._validated(
            existing.album_id, entry_date, title, content_html, plain_text
        )
        self.repo.update(
            entry_id, date_value, title_value, html, plain,
            valid_ids[0] if valid_ids else None,
        )
        if valid_ids:
            self.lib.collections_repo.add_to_album(existing.album_id, valid_ids)
        entry = self.repo.get(entry_id)
        assert entry is not None
        return entry

    def delete_entry(self, entry_id: int) -> int:
        """只删日记；照片继续留在照片库和这本书里。"""
        return self.repo.delete(entry_id)
