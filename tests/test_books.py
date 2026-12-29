"""书籍（手动分类）与封面编辑的数据层测试。"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.infra.db import Database
from photo_manager.infra.repositories import BOOK_SPINE_PALETTE
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.ui.book_cover import resolve_book_cover


def setup_env(workdir):
    paths = AppPaths(workdir / "appdata").ensure()
    lib = Library.open(paths)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "A.jpg", color=(180, 80, 60), taken="2024:05:01 10:00:00")
    b = make_jpeg(photos / "B.jpg", color=(60, 140, 200), taken="2024:06:02 11:00:00")
    c = make_jpeg(photos / "C.jpg", color=(60, 180, 90), taken="2024:07:03 12:00:00")
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    by = {p.filename: p for p in lib.photos.list_all()}
    return lib, Collections(lib), by


def test_schema_migration_from_v1_preserves_existing_books(workdir):
    db_path = workdir / "v1.db"
    con = sqlite3.connect(str(db_path))
    con.executescript(
        """
        CREATE TABLE albums (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            created_at TEXT NOT NULL
        );
        INSERT INTO albums (name, created_at) VALUES ('旧相册', '2025-01-01 00:00:00');
        PRAGMA user_version = 1;
        """
    )
    con.commit()
    con.close()
    db = Database(db_path)
    db.initialize()
    db.initialize()  # 幂等
    cols = {row[1] for row in db.query("PRAGMA table_info(albums)")}
    assert {
        "cover_mode", "cover_photo_id", "cover_image_path",
        "cover_focus_x", "cover_focus_y", "cover_zoom", "spine_color",
    } <= cols
    paths = AppPaths(workdir / "appdata_mig").ensure()
    lib = Library(db, paths)
    rows = lib.collections_repo.list_albums()
    assert len(rows) == 1
    old = rows[0]
    assert old.name == "旧相册"
    assert old.cover_mode == "auto" and old.cover_photo_id is None
    assert old.cover_image_path is None
    assert (old.cover_focus_x, old.cover_focus_y, old.cover_zoom) == (0.5, 0.5, 1.0)
    assert old.spine_color == "#C4532D"


def test_auto_photo_cover_and_fallbacks(workdir):
    lib, coll, by = setup_env(workdir)
    a, b, c = by["A.jpg"], by["B.jpg"], by["C.jpg"]
    album = coll.create_album("测试书")
    assert album.cover_mode == "auto" and album.spine_color in BOOK_SPINE_PALETTE
    coll.add_to_album(album.id, [a.id, b.id])
    other = coll.create_album("别的书")
    coll.add_to_album(other.id, [c.id])  # C 属于另一本书，不在本书内
    full = lib.collections_repo.get_album(album.id)
    assert full.count == 2

    # 自动封面：取书内第一张照片（拍摄时间新→旧：B，A）
    r = resolve_book_cover(lib, full)
    assert r.effective_mode == "auto" and r.photo is not None and r.photo.id == b.id
    assert r.count == 2 and r.subtitle() == "2 张照片"
    assert "第一张" in r.description()
    # 书内照片排序只含本书成员，并且新→旧
    assert [p.id for p in coll.photos_in_album(album.id)] == [b.id, a.id]

    # 用户指定书内照片作为封面，并自定义取景/缩放/书脊颜色
    updated = coll.apply_book_cover(
        album.id, mode="photo", photo_id=a.id,
        focus_x=0.2, focus_y=0.85, zoom=1.75, spine_color="#3f7d8c",
    )
    assert updated.cover_mode == "photo" and updated.cover_photo_id == a.id
    assert updated.spine_color == "#3F7D8C"
    assert updated.cover_focus_x == pytest.approx(0.2)
    assert updated.cover_focus_y == pytest.approx(0.85)
    assert updated.cover_zoom == pytest.approx(1.75)
    r = resolve_book_cover(lib, updated)
    assert r.effective_mode == "photo" and r.photo is not None and r.photo.id == a.id
    assert r.description() == "书中照片"
    assert (r.focus_x, r.focus_y, r.zoom) == (pytest.approx(0.2), pytest.approx(0.85), pytest.approx(1.75))
    visual = r.visual(None)
    assert visual.title == "测试书" and visual.spine_color == "#3F7D8C" and visual.image is None

    # 不能指定不在书内的照片
    with pytest.raises(ValueError):
        coll.apply_book_cover(album.id, mode="photo", photo_id=c.id)
    # 非法书脊色 / 未知模式
    with pytest.raises(ValueError):
        coll.apply_book_cover(album.id, mode="auto", spine_color="red")
    with pytest.raises(ValueError):
        coll.apply_book_cover(album.id, mode="face")

    # 把当前封面照片移出书籍 → 自动回退到第一张，取景重置
    coll.remove_from_album(album.id, [a.id])
    full = lib.collections_repo.get_album(album.id)
    r = resolve_book_cover(lib, full)
    assert r.effective_mode == "auto" and r.fallback is True
    assert r.photo is not None and r.photo.id == b.id
    assert (r.focus_x, r.focus_y, r.zoom) == (0.5, 0.5, 1.0)
    assert "不可用" in r.description()

    # 移出最后一张照片 → 布面空书
    coll.remove_from_album(album.id, [b.id])
    empty = lib.collections_repo.get_album(album.id)
    r = resolve_book_cover(lib, empty)
    assert r.photo is None and r.count == 0 and r.effective_mode == "auto"
    assert r.subtitle() == "空书 · 待收录"
    assert "默认布面" in r.description()

    # 自动模式 + 极限值会被钳制
    clamped = coll.apply_book_cover(album.id, mode="auto", focus_x=-1.0, focus_y=2.0, zoom=9)
    assert clamped.cover_mode == "auto" and clamped.cover_photo_id is None
    assert (clamped.cover_focus_x, clamped.cover_focus_y, clamped.cover_zoom) == (0.0, 1.0, 3.0)


def test_custom_cover_copy_replace_reuse_and_cleanup(workdir):
    lib, coll, by = setup_env(workdir)
    album = coll.create_album("自定义封面")
    coll.add_to_album(album.id, [by["A.jpg"].id])
    covers = coll.covers_dir()
    source1 = make_jpeg(workdir / "外部封面1.jpg", color=(30, 120, 170), size=(900, 600))
    source2 = make_jpeg(workdir / "外部封面2.jpg", color=(170, 90, 30), size=(600, 900))

    updated = coll.apply_book_cover(
        album.id, mode="custom", custom_source=str(source1),
        focus_x=0.35, focus_y=0.65, zoom=1.4, spine_color="#7D5E8C",
    )
    first_file = Path(updated.cover_image_path or "")
    assert updated.cover_mode == "custom" and updated.cover_photo_id is None
    assert first_file.is_file() and first_file.parent == covers
    assert first_file != source1 and source1.exists()
    assert first_file.read_bytes()[:2] == b"\xff\xd8"
    r = resolve_book_cover(lib, updated)
    assert r.effective_mode == "custom" and r.custom_path == str(first_file) and r.photo is None
    assert r.description() == "自定义图片"
    assert (r.focus_x, r.focus_y, r.zoom) == (pytest.approx(0.35), pytest.approx(0.65), pytest.approx(1.4))

    # 沿用已有副本（只改书脊颜色/取景）不会生成两份文件
    reused = coll.apply_book_cover(
        album.id, mode="custom", existing_path=str(first_file),
        focus_x=0.5, focus_y=0.5, zoom=1.0, spine_color="#D39A3C",
    )
    assert reused.cover_image_path == str(first_file) and first_file.exists()
    assert [p.name for p in covers.iterdir()] == [first_file.name]

    # 上传新图片替换旧副本：旧副本被清理，新原图不动
    replaced = coll.apply_book_cover(album.id, mode="custom", custom_source=str(source2), spine_color="#D39A3C")
    second_file = Path(replaced.cover_image_path or "")
    assert second_file.is_file() and second_file != first_file
    assert not first_file.exists() and source2.exists()
    assert [p.name for p in covers.iterdir()] == [second_file.name]

    # 切回自动：自定义副本被清理；设置清空
    auto = coll.apply_book_cover(album.id, mode="auto", spine_color="#D39A3C")
    assert auto.cover_mode == "auto" and auto.cover_image_path is None
    assert not second_file.exists() and source2.exists()
    assert list(covers.iterdir()) == []

    # 无文件 / 损坏图片 / 缺少 custom 来源均报错且不写文件
    with pytest.raises(ValueError):
        coll.apply_book_cover(album.id, mode="custom", custom_source=str(workdir / "不存在.jpg"))
    bad = workdir / "不是图片.jpg"
    bad.write_bytes(b"this is not an image")
    with pytest.raises(ValueError):
        coll.apply_book_cover(album.id, mode="custom", custom_source=str(bad))
    with pytest.raises(ValueError):
        coll.apply_book_cover(album.id, mode="custom")
    assert list(covers.iterdir()) == []
    assert lib.collections_repo.get_album(album.id).cover_mode == "auto"

    # 删除书籍时，它的自定义封面副本一并清理，原图不受影响
    again = coll.apply_book_cover(album.id, mode="custom", custom_source=str(source1))
    stored = Path(again.cover_image_path or "")
    assert stored.is_file()
    coll.delete_album(album.id)
    assert lib.collections_repo.get_album(album.id) is None
    assert not stored.exists() and source1.exists()
    assert lib.photos.get(by["A.jpg"].id) is not None  # 照片仍留在照片库


def test_default_spine_colors_cycle_by_creation_order(workdir):
    lib, coll, by = setup_env(workdir)
    created = [coll.create_album(f"书{i}") for i in range(3)]
    assert [a.spine_color for a in created] == BOOK_SPINE_PALETTE[:3]
    fresh = [lib.collections_repo.get_album(a.id) for a in created]
    assert all(a.cover_mode == "auto" for a in fresh if a is not None)
    assert [a.name for a in lib.collections_repo.albums_for_photo(by["A.jpg"].id)] == []
