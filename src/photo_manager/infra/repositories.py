"""数据访问层：只负责 SQL，不做业务判断。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Any, Iterable

from ..domain.models import Album, DiaryEntry, Photo, Source, Tag
from .db import Database
from .files import now_str

PHOTO_COLUMNS = (
    "path", "source_id", "filename", "ext", "size", "mtime_ns", "width", "height",
    "taken_at", "camera_make", "camera_model", "lens", "aperture", "shutter", "iso",
    "focal_length", "orientation", "is_raw", "hash_fast", "hash_full", "thumb_key",
    "favorite", "rating", "missing", "added_at",
)


class PhotoRepo:
    def __init__(self, db: Database):
        self.db = db

    def get(self, photo_id: int) -> Photo | None:
        rows = self.db.query("SELECT * FROM photos WHERE id = ?", (photo_id,))
        return Photo.from_row(rows[0]) if rows else None

    def get_many(self, ids: Iterable[int]) -> list[Photo]:
        id_list = list(dict.fromkeys(int(i) for i in ids))
        if not id_list:
            return []
        placeholders = ",".join("?" * len(id_list))
        rows = self.db.query(f"SELECT * FROM photos WHERE id IN ({placeholders})", id_list)
        by_id = {r["id"]: Photo.from_row(r) for r in rows}
        return [by_id[i] for i in id_list if i in by_id]

    def get_by_path(self, path: str) -> Photo | None:
        rows = self.db.query("SELECT * FROM photos WHERE path = ?", (path,))
        return Photo.from_row(rows[0]) if rows else None

    def list_all(self, include_missing: bool = True) -> list[Photo]:
        sql = "SELECT * FROM photos"
        if not include_missing:
            sql += " WHERE missing = 0"
        sql += " ORDER BY id"
        return [Photo.from_row(r) for r in self.db.query(sql)]

    def list_by_source(self, source_id: int) -> list[Photo]:
        rows = self.db.query("SELECT * FROM photos WHERE source_id = ?", (source_id,))
        return [Photo.from_row(r) for r in rows]

    def insert(self, data: dict[str, Any]) -> int:
        clean = {k: v for k, v in data.items() if k in PHOTO_COLUMNS}
        clean.setdefault("added_at", now_str())
        cols = ", ".join(clean)
        marks = ", ".join("?" * len(clean))
        values = [int(v) if isinstance(v, bool) else v for v in clean.values()]
        with self.db.tx() as conn:
            cur = conn.execute(f"INSERT INTO photos ({cols}) VALUES ({marks})", values)
            return int(cur.lastrowid)

    def update(self, photo_id: int, **fields: Any) -> None:
        clean = {k: v for k, v in fields.items() if k in PHOTO_COLUMNS and k != "added_at"}
        if not clean:
            return
        assignments = ", ".join(f"{k} = ?" for k in clean)
        values = [int(v) if isinstance(v, bool) else v for v in clean.values()]
        values.append(photo_id)
        with self.db.tx() as conn:
            conn.execute(f"UPDATE photos SET {assignments} WHERE id = ?", values)

    def update_many(self, ids: Iterable[int], **fields: Any) -> None:
        id_list = list(dict.fromkeys(int(i) for i in ids))
        clean = {k: v for k, v in fields.items() if k in PHOTO_COLUMNS and k != "added_at"}
        if not id_list or not clean:
            return
        assignments = ", ".join(f"{k} = ?" for k in clean)
        values: list[Any] = [int(v) if isinstance(v, bool) else v for v in clean.values()]
        placeholders = ",".join("?" * len(id_list))
        values.extend(id_list)
        with self.db.tx() as conn:
            conn.execute(f"UPDATE photos SET {assignments} WHERE id IN ({placeholders})", values)

    def delete(self, ids: Iterable[int]) -> int:
        id_list = list(dict.fromkeys(int(i) for i in ids))
        if not id_list:
            return 0
        placeholders = ",".join("?" * len(id_list))
        with self.db.tx() as conn:
            cur = conn.execute(f"DELETE FROM photos WHERE id IN ({placeholders})", id_list)
            return cur.rowcount

    def find_missing_by_hash(self, hash_fast: str, exclude_id: int | None = None) -> Photo | None:
        rows = self.db.query(
            "SELECT * FROM photos WHERE missing = 1 AND hash_fast = ? ORDER BY id LIMIT 1",
            (hash_fast,),
        )
        if not rows:
            return None
        photo = Photo.from_row(rows[0])
        if exclude_id is not None and photo.id == exclude_id:
            return None
        return photo

    def mark_missing_except(self, source_id: int, keep_paths: set[str]) -> int:
        """把该来源下本次扫描未发现的照片标记为缺失，返回新标记数量。"""
        rows = self.db.query(
            "SELECT id, path FROM photos WHERE source_id = ? AND missing = 0", (source_id,)
        )
        to_mark = [r["id"] for r in rows if r["path"] not in keep_paths]
        if not to_mark:
            return 0
        placeholders = ",".join("?" * len(to_mark))
        with self.db.tx() as conn:
            conn.execute(
                f"UPDATE photos SET missing = 1 WHERE id IN ({placeholders})", to_mark
            )
        return len(to_mark)

    def count_missing(self, source_id: int | None = None) -> int:
        if source_id is None:
            value = self.db.scalar("SELECT COUNT(*) FROM photos WHERE missing = 1")
        else:
            value = self.db.scalar(
                "SELECT COUNT(*) FROM photos WHERE source_id = ? AND missing = 1", (source_id,)
            )
        return int(value or 0)


class SourceRepo:
    def __init__(self, db: Database):
        self.db = db

    def list_all(self) -> list[Source]:
        return [Source(**dict(r)) for r in self.db.query("SELECT * FROM sources ORDER BY id")]

    def get(self, source_id: int) -> Source | None:
        rows = self.db.query("SELECT * FROM sources WHERE id = ?", (source_id,))
        return Source(**dict(rows[0])) if rows else None

    def get_by_path(self, path: str) -> Source | None:
        rows = self.db.query("SELECT * FROM sources WHERE path = ?", (path,))
        return Source(**dict(rows[0])) if rows else None

    def insert(self, path: str) -> int:
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT INTO sources (path, added_at) VALUES (?, ?)", (path, now_str())
            )
            return int(cur.lastrowid)

    def touch_scan(self, source_id: int) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE sources SET last_scan_at = ? WHERE id = ?", (now_str(), source_id)
            )

    def delete(self, source_id: int) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))


TAG_PALETTE = [
    "#C4532D", "#3F78A8", "#4C8A68", "#B85778", "#7A63B0",
    "#A8812A", "#2F8791", "#9E5947", "#66853B", "#6F7784",
]

# 书架上的精装书脊布料色：默认按新建顺序循环取用，之后可在「编辑封面」里改
BOOK_SPINE_PALETTE = [
    "#B9522E", "#D39A3C", "#3F7D8C", "#4D7C5B", "#7D5E8C", "#B06678",
    "#8A6A4F", "#364B63", "#6E7C54", "#A65D45", "#54555E", "#C2A87C",
]

ALBUM_COVER_FIELDS = frozenset({
    "cover_mode", "cover_photo_id", "cover_image_path",
    "cover_focus_x", "cover_focus_y", "cover_zoom", "spine_color",
})


class CollectionRepo:
    def __init__(self, db: Database):
        self.db = db

    # ---------- 相册 ----------
    def list_albums(self) -> list[Album]:
        rows = self.db.query(
            """
            SELECT a.id, a.name, a.created_at,
                   a.cover_mode, a.cover_photo_id, a.cover_image_path,
                   a.cover_focus_x, a.cover_focus_y, a.cover_zoom, a.spine_color,
                   SUM(CASE WHEN p.id IS NOT NULL AND p.missing = 0 THEN 1 ELSE 0 END) AS count
            FROM albums a
            LEFT JOIN album_photos ap ON ap.album_id = a.id
            LEFT JOIN photos p ON p.id = ap.photo_id
            GROUP BY a.id
            ORDER BY a.id
            """
        )
        return [
            Album(
                id=r["id"], name=r["name"], created_at=r["created_at"], count=r["count"] or 0,
                cover_mode=r["cover_mode"] or "auto",
                cover_photo_id=r["cover_photo_id"],
                cover_image_path=r["cover_image_path"],
                cover_focus_x=float(r["cover_focus_x"] if r["cover_focus_x"] is not None else 0.5),
                cover_focus_y=float(r["cover_focus_y"] if r["cover_focus_y"] is not None else 0.5),
                cover_zoom=float(r["cover_zoom"] if r["cover_zoom"] is not None else 1.0),
                spine_color=r["spine_color"] or "#C4532D",
            )
            for r in rows
        ]

    def get_album(self, album_id: int) -> Album | None:
        for album in self.list_albums():
            if album.id == album_id:
                return album
        return None

    def create_album(self, name: str) -> Album:
        name = name.strip()
        if not name:
            raise ValueError("相册名称不能为空")
        created = now_str()
        spine_color = BOOK_SPINE_PALETTE[len(self.list_albums()) % len(BOOK_SPINE_PALETTE)]
        try:
            with self.db.tx() as conn:
                cur = conn.execute(
                    "INSERT INTO albums (name, created_at, spine_color) VALUES (?, ?, ?)",
                    (name, created, spine_color),
                )
                album_id = int(cur.lastrowid)
        except sqlite3.IntegrityError:
            raise ValueError(f"已存在名为“{name}”的相册") from None
        return Album(
            id=album_id, name=name, created_at=created, count=0, spine_color=spine_color
        )

    def rename_album(self, album_id: int, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("相册名称不能为空")
        try:
            with self.db.tx() as conn:
                conn.execute("UPDATE albums SET name = ? WHERE id = ?", (name, album_id))
        except sqlite3.IntegrityError:
            raise ValueError(f"已存在名为“{name}”的相册") from None

    def delete_album(self, album_id: int) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM albums WHERE id = ?", (album_id,))

    def add_to_album(self, album_id: int, photo_ids: Iterable[int]) -> int:
        ids = list(dict.fromkeys(int(i) for i in photo_ids))
        if not ids:
            return 0
        now = now_str()
        with self.db.tx() as conn:
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO album_photos (album_id, photo_id, added_at) VALUES (?, ?, ?)",
                [(album_id, pid, now) for pid in ids],
            )
            return conn.total_changes - before

    def remove_from_album(self, album_id: int, photo_ids: Iterable[int]) -> int:
        ids = list(dict.fromkeys(int(i) for i in photo_ids))
        if not ids:
            return 0
        placeholders = ",".join("?" * len(ids))
        with self.db.tx() as conn:
            cur = conn.execute(
                f"DELETE FROM album_photos WHERE album_id = ? AND photo_id IN ({placeholders})",
                [album_id, *ids],
            )
            return cur.rowcount

    def albums_for_photo(self, photo_id: int) -> list[Album]:
        rows = self.db.query(
            """
            SELECT a.id, a.name, a.created_at
            FROM albums a JOIN album_photos ap ON ap.album_id = a.id
            WHERE ap.photo_id = ? ORDER BY a.id
            """,
            (photo_id,),
        )
        return [Album(id=r["id"], name=r["name"], created_at=r["created_at"]) for r in rows]

    def update_album_cover(self, album_id: int, fields: dict[str, Any]) -> None:
        clean = {k: v for k, v in fields.items() if k in ALBUM_COVER_FIELDS}
        if not clean:
            return
        assignments = ", ".join(f"{k} = ?" for k in clean)
        with self.db.tx() as conn:
            conn.execute(
                f"UPDATE albums SET {assignments} WHERE id = ?", [*clean.values(), album_id]
            )

    def update_album_name(self, album_id: int, name: str) -> None:
        self.rename_album(album_id, name)

    def list_album_photos(self, album_id: int) -> list[Photo]:
        """某本书中仍在库里的照片，按拍摄时间新→旧、入库编号排序。"""
        rows = self.db.query(
            """
            SELECT p.* FROM photos p
            JOIN album_photos ap ON ap.photo_id = p.id
            WHERE ap.album_id = ? AND p.missing = 0
            ORDER BY COALESCE(p.taken_at, '') DESC, p.id DESC
            """,
            (album_id,),
        )
        return [Photo.from_row(r) for r in rows]

    def album_has_photo(self, album_id: int, photo_id: int) -> bool:
        row = self.db.query(
            "SELECT 1 FROM album_photos WHERE album_id = ? AND photo_id = ? LIMIT 1",
            (album_id, photo_id),
        )
        return bool(row)

    # ---------- 标签 ----------
    def list_tags(self) -> list[Tag]:
        rows = self.db.query(
            """
            SELECT t.id, t.name, t.color,
                   SUM(CASE WHEN p.id IS NOT NULL AND p.missing = 0 THEN 1 ELSE 0 END) AS count
            FROM tags t
            LEFT JOIN photo_tags pt ON pt.tag_id = t.id
            LEFT JOIN photos p ON p.id = pt.photo_id
            GROUP BY t.id
            ORDER BY t.id
            """
        )
        return [Tag(id=r["id"], name=r["name"], color=r["color"], count=r["count"] or 0) for r in rows]

    def get_tag(self, tag_id: int) -> Tag | None:
        for tag in self.list_tags():
            if tag.id == tag_id:
                return tag
        return None

    def create_tag(self, name: str, color: str | None = None) -> Tag:
        name = name.strip()
        if not name:
            raise ValueError("标签名称不能为空")
        if color is None:
            existing = len(self.list_tags())
            color = TAG_PALETTE[existing % len(TAG_PALETTE)]
        try:
            with self.db.tx() as conn:
                cur = conn.execute("INSERT INTO tags (name, color) VALUES (?, ?)", (name, color))
                tag_id = int(cur.lastrowid)
        except sqlite3.IntegrityError:
            raise ValueError(f"已存在名为“{name}”的标签") from None
        return Tag(id=tag_id, name=name, color=color, count=0)

    def rename_tag(self, tag_id: int, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("标签名称不能为空")
        try:
            with self.db.tx() as conn:
                conn.execute("UPDATE tags SET name = ? WHERE id = ?", (name, tag_id))
        except sqlite3.IntegrityError:
            raise ValueError(f"已存在名为“{name}”的标签") from None

    def delete_tag(self, tag_id: int) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))

    def add_tags(self, photo_ids: Iterable[int], tag_ids: Iterable[int]) -> int:
        pids = list(dict.fromkeys(int(i) for i in photo_ids))
        tids = list(dict.fromkeys(int(i) for i in tag_ids))
        if not pids or not tids:
            return 0
        with self.db.tx() as conn:
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO photo_tags (photo_id, tag_id) VALUES (?, ?)",
                [(pid, tid) for pid in pids for tid in tids],
            )
            return conn.total_changes - before

    def remove_tags(self, photo_ids: Iterable[int], tag_ids: Iterable[int]) -> int:
        pids = list(dict.fromkeys(int(i) for i in photo_ids))
        tids = list(dict.fromkeys(int(i) for i in tag_ids))
        if not pids or not tids:
            return 0
        pp = ",".join("?" * len(pids))
        tp = ",".join("?" * len(tids))
        with self.db.tx() as conn:
            cur = conn.execute(
                f"DELETE FROM photo_tags WHERE photo_id IN ({pp}) AND tag_id IN ({tp})",
                [*pids, *tids],
            )
            return cur.rowcount

    def tags_for_photo(self, photo_id: int) -> list[Tag]:
        rows = self.db.query(
            """
            SELECT t.id, t.name, t.color
            FROM tags t JOIN photo_tags pt ON pt.tag_id = t.id
            WHERE pt.photo_id = ? ORDER BY t.id
            """,
            (photo_id,),
        )
        return [Tag(id=r["id"], name=r["name"], color=r["color"]) for r in rows]


class OperationRepo:
    def __init__(self, db: Database):
        self.db = db

    def insert(self, kind: str, description: str, payload: Any) -> int:
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT INTO operations (kind, description, payload, created_at) VALUES (?, ?, ?, ?)",
                (kind, description, json.dumps(payload, ensure_ascii=False), now_str()),
            )
            return int(cur.lastrowid)

    def latest_undoable(self, kind: str) -> dict[str, Any] | None:
        rows = self.db.query(
            "SELECT * FROM operations WHERE kind = ? AND undone_at IS NULL ORDER BY id DESC LIMIT 1",
            (kind,),
        )
        if not rows:
            return None
        row = dict(rows[0])
        row["payload"] = json.loads(row["payload"])
        return row

    def update_payload(self, op_id: int, payload: Any, undone: bool = False) -> None:
        with self.db.tx() as conn:
            if undone:
                conn.execute(
                    "UPDATE operations SET payload = ?, undone_at = ? WHERE id = ?",
                    (json.dumps(payload, ensure_ascii=False), now_str(), op_id),
                )
            else:
                conn.execute(
                    "UPDATE operations SET payload = ? WHERE id = ?",
                    (json.dumps(payload, ensure_ascii=False), op_id),
                )


class DiaryRepo:
    """书内日记的存取。正文以 Qt 富文本 HTML 保存，照片仅保存 photo:ID 引用。"""

    _FIELDS = ("entry_date", "title", "content_html", "plain_text", "first_photo_id")

    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _entry(row: Any) -> DiaryEntry:
        return DiaryEntry(
            id=int(row["id"]),
            album_id=int(row["album_id"]),
            entry_date=row["entry_date"],
            title=row["title"] or "",
            content_html=row["content_html"] or "",
            plain_text=row["plain_text"] or "",
            first_photo_id=row["first_photo_id"],
            created_at=row["created_at"] or "",
            updated_at=row["updated_at"] or "",
        )

    def list_entries(self, album_id: int) -> list[DiaryEntry]:
        rows = self.db.query(
            "SELECT * FROM diary_entries WHERE album_id = ? ORDER BY entry_date DESC, id DESC",
            (album_id,),
        )
        return [self._entry(r) for r in rows]

    def get(self, entry_id: int) -> DiaryEntry | None:
        rows = self.db.query("SELECT * FROM diary_entries WHERE id = ?", (entry_id,))
        return self._entry(rows[0]) if rows else None

    def insert(self, album_id: int, entry_date: str, title: str, content_html: str,
               plain_text: str, first_photo_id: int | None) -> int:
        now = now_str()
        with self.db.tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO diary_entries
                    (album_id, entry_date, title, content_html, plain_text, first_photo_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (album_id, entry_date, title, content_html, plain_text, first_photo_id, now, now),
            )
            return int(cur.lastrowid)

    def update(self, entry_id: int, entry_date: str, title: str, content_html: str,
               plain_text: str, first_photo_id: int | None) -> None:
        with self.db.tx() as conn:
            conn.execute(
                """
                UPDATE diary_entries
                SET entry_date = ?, title = ?, content_html = ?, plain_text = ?,
                    first_photo_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (entry_date, title, content_html, plain_text, first_photo_id, now_str(), entry_id),
            )

    def delete(self, entry_id: int) -> int:
        with self.db.tx() as conn:
            cur = conn.execute("DELETE FROM diary_entries WHERE id = ?", (entry_id,))
            return cur.rowcount

    def count(self, album_id: int | None = None) -> int:
        if album_id is None:
            value = self.db.scalar("SELECT COUNT(*) FROM diary_entries")
        else:
            value = self.db.scalar(
                "SELECT COUNT(*) FROM diary_entries WHERE album_id = ?", (album_id,)
            )
        return int(value or 0)

    def latest_for_album(self, album_id: int) -> DiaryEntry | None:
        entries = self.list_entries(album_id)
        return entries[0] if entries else None
