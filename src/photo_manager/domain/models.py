"""领域模型。"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any


@dataclass(slots=True)
class Photo:
    id: int
    path: str
    source_id: int | None
    filename: str
    ext: str
    size: int
    mtime_ns: int
    width: int | None = None
    height: int | None = None
    taken_at: str | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens: str | None = None
    aperture: float | None = None
    shutter: str | None = None
    iso: int | None = None
    focal_length: float | None = None
    orientation: int = 1
    is_raw: bool = False
    hash_fast: str | None = None
    hash_full: str | None = None
    thumb_key: str | None = None
    favorite: bool = False
    rating: int = 0
    missing: bool = False
    added_at: str = ""

    @classmethod
    def from_row(cls, row: Any) -> "Photo":
        data = dict(row)
        data["is_raw"] = bool(data.get("is_raw"))
        data["favorite"] = bool(data.get("favorite"))
        data["missing"] = bool(data.get("missing"))
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass(slots=True)
class PhotoMetadata:
    """从文件读取/推断出的元数据（与数据库无关）。"""
    width: int | None = None
    height: int | None = None
    taken_at: str | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens: str | None = None
    aperture: float | None = None
    shutter: str | None = None
    iso: int | None = None
    focal_length: float | None = None
    orientation: int = 1


@dataclass(slots=True)
class Album:
    """书籍（书籍即用户亲手建立的分类，每本书对应一个相册）。"""
    id: int
    name: str
    created_at: str
    count: int = 0
    cover_mode: str = "auto"          # auto | photo | custom
    cover_photo_id: int | None = None
    cover_image_path: str | None = None
    cover_focus_x: float = 0.5
    cover_focus_y: float = 0.5
    cover_zoom: float = 1.0
    spine_color: str = "#C4532D"


@dataclass(slots=True)
class Tag:
    id: int
    name: str
    color: str
    count: int = 0


@dataclass(slots=True)
class Source:
    id: int
    path: str
    added_at: str
    last_scan_at: str | None = None


@dataclass
class SearchQuery:
    view: str = "all"  # all | favorites | recent | missing | timeline | album | tag
    year: int | None = None
    month: int | None = None
    album_id: int | None = None
    tag_id: int | None = None
    text: str = ""
    format: str = ""  # "" | raw | jpeg | other
    sort: str = "taken_desc"
    min_rating: int = 0


@dataclass
class DuplicateGroup:
    size: int
    hash_full: str
    photos: list[Photo] = field(default_factory=list)


@dataclass
class OrganizeOptions:
    root: str
    folder_scheme: str = "ym"  # ym | ymd | date | none
    pattern: str = "{date}_{time}_{name}"


@dataclass
class PlanItem:
    photo_id: int
    old_path: str
    new_path: str
    action: str  # move | keep | conflict
    reason: str = ""


@dataclass
class OrganizePlan:
    items: list[PlanItem] = field(default_factory=list)

    @property
    def moves(self) -> list[PlanItem]:
        return [i for i in self.items if i.action == "move"]

    @property
    def keeps(self) -> list[PlanItem]:
        return [i for i in self.items if i.action == "keep"]

    @property
    def conflicts(self) -> list[PlanItem]:
        return [i for i in self.items if i.action == "conflict"]


@dataclass
class OrganizeResult:
    moved: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    cancelled: bool = False
    operation_id: int | None = None


@dataclass(slots=True)
class DiaryEntry:
    """书内的一篇日记：日期 + 标题 + 富文本内容（可含字体、字号与 photo:ID 内嵌照片）。"""
    id: int
    album_id: int
    entry_date: str              # YYYY-MM-DD
    title: str
    content_html: str
    plain_text: str
    first_photo_id: int | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass
class UndoResult:
    restored: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    description: str = ""
    nothing_to_undo: bool = False
