"""搜索与筛选：把界面查询翻译为参数化 SQL。"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from ..domain import rules
from ..domain.models import Album, Photo, SearchQuery, Tag
from .library import Library

SORT_OPTIONS: list[tuple[str, str]] = [
    ("taken_desc", "拍摄时间：新 → 旧"),
    ("taken_asc", "拍摄时间：旧 → 新"),
    ("added_desc", "最近导入优先"),
    ("filename", "文件名 A → Z"),
    ("rating_desc", "评分高 → 低"),
]


def _like_pattern(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class SearchService:
    def __init__(self, library: Library):
        self.lib = library
        self.db = library.db

    # ---------- 查询 ----------
    def search(self, q: SearchQuery) -> list[Photo]:
        where: list[str] = []
        params: list[object] = []
        joins: list[str] = []
        view = q.view
        if view == "album":
            if q.album_id is None:
                return []
            joins.append("JOIN album_photos ap ON ap.photo_id = p.id AND ap.album_id = ?")
            params.append(q.album_id)
            where.append("p.missing = 0")
        elif view == "tag":
            if q.tag_id is None:
                return []
            joins.append("JOIN photo_tags pt ON pt.photo_id = p.id AND pt.tag_id = ?")
            params.append(q.tag_id)
            where.append("p.missing = 0")
        elif view == "missing":
            where.append("p.missing = 1")
        elif view == "favorites":
            where.append("p.missing = 0 AND p.favorite = 1")
        elif view == "recent":
            cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            where.append("p.missing = 0 AND p.added_at >= ?")
            params.append(cutoff)
        elif view == "timeline":
            where.append("p.missing = 0")
            if q.year is not None:
                where.append("substr(p.taken_at, 1, 4) = ?")
                params.append(f"{int(q.year):04d}")
            if q.month is not None:
                where.append("substr(p.taken_at, 6, 2) = ?")
                params.append(f"{int(q.month):02d}")
        else:  # all
            where.append("p.missing = 0")

        for token in q.text.split():
            pattern = _like_pattern(token)
            where.append(
                "(p.filename LIKE ? ESCAPE '\\' "
                "OR IFNULL(p.camera_model, '') LIKE ? ESCAPE '\\' "
                "OR IFNULL(p.camera_make, '') LIKE ? ESCAPE '\\' "
                "OR IFNULL(p.lens, '') LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern] * 4)

        if q.format == "raw":
            where.append("p.is_raw = 1")
        elif q.format == "jpeg":
            where.append("p.is_raw = 0 AND p.ext IN ('jpg','jpeg','jpe','jfif')")
        elif q.format == "other":
            where.append("p.is_raw = 0 AND p.ext NOT IN ('jpg','jpeg','jpe','jfif')")

        if q.min_rating > 0:
            where.append("p.rating >= ?")
            params.append(int(q.min_rating))

        order = {
            "taken_desc": "COALESCE(p.taken_at, '') DESC, p.id DESC",
            "taken_asc": "COALESCE(p.taken_at, '') ASC, p.id ASC",
            "added_desc": "p.added_at DESC, p.id DESC",
            "filename": "p.filename COLLATE NOCASE ASC, p.id ASC",
            "rating_desc": "p.rating DESC, p.favorite DESC, COALESCE(p.taken_at, '') DESC, p.id DESC",
        }.get(q.sort, "COALESCE(p.taken_at, '') DESC, p.id DESC")

        sql = (
            "SELECT p.* FROM photos p "
            + " ".join(joins)
            + (" WHERE " + " AND ".join(where) if where else "")
            + f" ORDER BY {order}"
        )
        return [Photo.from_row(r) for r in self.db.query(sql, params)]

    # ---------- 计数 ----------
    def counts(self) -> dict[str, int]:
        row = self.db.query(
            """
            SELECT
              COALESCE(SUM(CASE WHEN missing = 0 THEN 1 ELSE 0 END), 0) AS all_count,
              COALESCE(SUM(CASE WHEN missing = 0 AND favorite = 1 THEN 1 ELSE 0 END), 0) AS favorites,
              COALESCE(SUM(CASE WHEN missing = 0 AND is_raw = 1 THEN 1 ELSE 0 END), 0) AS raw,
              COALESCE(SUM(CASE WHEN missing = 0 AND is_raw = 0 AND ext IN ('jpg','jpeg','jpe','jfif') THEN 1 ELSE 0 END), 0) AS jpeg,
              COALESCE(SUM(CASE WHEN missing = 0 AND is_raw = 0 AND ext NOT IN ('jpg','jpeg','jpe','jfif') THEN 1 ELSE 0 END), 0) AS other,
              COALESCE(SUM(CASE WHEN missing = 1 THEN 1 ELSE 0 END), 0) AS missing,
              COALESCE(SUM(CASE WHEN missing = 0 THEN size ELSE 0 END), 0) AS total_size
            FROM photos
            """
        )[0]
        cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        recent = int(self.db.scalar(
            "SELECT COUNT(*) FROM photos WHERE missing = 0 AND added_at >= ?", (cutoff,)
        ) or 0)
        return {
            "all": int(row["all_count"]),
            "favorites": int(row["favorites"]),
            "recent": recent,
            "missing": int(row["missing"]),
            "raw": int(row["raw"]),
            "jpeg": int(row["jpeg"]),
            "other": int(row["other"]),
            "total_size": int(row["total_size"]),
        }

    def timeline_counts(self) -> tuple[list[tuple[str, int]], dict[tuple[str, str], int]]:
        rows = self.db.query(
            """
            SELECT substr(taken_at, 1, 4) AS y, substr(taken_at, 6, 2) AS m, COUNT(*) AS c
            FROM photos
            WHERE missing = 0 AND taken_at IS NOT NULL AND length(taken_at) >= 7
            GROUP BY y, m
            ORDER BY y DESC, m DESC
            """
        )
        year_totals: dict[str, int] = defaultdict(int)
        months: dict[tuple[str, str], int] = {}
        for r in rows:
            y, m = str(r["y"]), str(r["m"])
            if not y.isdigit() or not m.isdigit():
                continue
            months[(y, m)] = int(r["c"])
            year_totals[y] += int(r["c"])
        years = sorted(year_totals.items(), key=lambda kv: kv[0], reverse=True)
        return years, months

    def albums(self) -> list[Album]:
        return self.lib.collections_repo.list_albums()

    def tags(self) -> list[Tag]:
        return self.lib.collections_repo.list_tags()

    # ---------- 标题 ----------
    def title_for(self, q: SearchQuery) -> str:
        if q.view == "favorites":
            return "收藏"
        if q.view == "recent":
            return "最近导入"
        if q.view == "missing":
            return "缺失文件"
        if q.view == "album":
            album = self.lib.collections_repo.get_album(q.album_id or -1)
            return f"《{album.name}》" if album else "书籍"
        if q.view == "tag":
            tag = self.lib.collections_repo.get_tag(q.tag_id or -1)
            return f"标签 · {tag.name}" if tag else "标签"
        if q.view == "timeline":
            year = f"{q.year}年" if q.year is not None else ""
            month = f"{int(q.month)}月" if q.month is not None else ""
            return f"{year}{month}" or "时间轴"
        return "全部照片"


__all__ = ["SearchService", "SORT_OPTIONS", "rules"]
