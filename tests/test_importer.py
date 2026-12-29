from __future__ import annotations

import os
import time

import pytest
from PIL import Image

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library


def make_library(workdir) -> Library:
    paths = AppPaths(workdir / "appdata").ensure()
    return Library.open(paths)


def test_initial_scan_incremental_and_metadata(workdir):
    lib = make_library(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    make_jpeg(photos / "a.jpg", color=(200, 100, 50), taken="2024:05:01 10:20:30")
    make_jpeg(photos / "sub" / "b.jpg", color=(50, 100, 200), taken="2024:06:02 08:00:00", model="ILCE-7RM5")
    Image.new("RGB", (640, 480), (30, 160, 90)).save(photos / "c.png")
    (photos / "ignore.txt").write_text("not a photo", encoding="utf-8")
    (photos / ".hidden.jpg").write_bytes(b"hidden")

    importer = Importer(lib)
    source, created = importer.register_folder(str(photos))
    assert created and source.path == str(photos)
    progress: list[tuple[int, int, str]] = []
    result = importer.scan_source(source.id, progress=lambda c, t, label: progress.append((c, t, label)))
    assert result.cancelled is False
    assert (result.added, result.updated, result.skipped, result.missing, result.relocated) == (3, 0, 0, 0, 0)
    assert result.total == 3
    assert result.errors == []
    assert any(total == 3 for _, total, _ in progress)

    all_photos = lib.photos.list_all()
    assert len(all_photos) == 3
    by_name = {p.filename: p for p in all_photos}
    a = by_name["a.jpg"]
    assert a.taken_at == "2024-05-01 10:20:30"
    assert a.camera_model == "ILCE-7M4"
    assert a.ext == "jpg" and a.is_raw is False and a.missing is False
    assert a.width == 1200 and a.height == 800
    assert a.thumb_key and a.hash_fast and a.source_id == source.id
    assert by_name["b.jpg"].camera_model == "ILCE-7RM5"
    c = by_name["c.png"]
    assert c.ext == "png" and c.taken_at is not None and c.camera_model is None

    # 第二次扫描：未变化的全部跳过
    again = importer.scan_source(source.id)
    assert (again.added, again.updated, again.skipped, again.missing) == (0, 0, 3, 0)
    assert len(lib.photos.list_all()) == 3


def test_modified_file_is_updated(workdir):
    lib = make_library(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    path = make_jpeg(photos / "a.jpg", color=(10, 20, 30), taken="2024:05:01 10:00:00")
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    old = lib.photos.get_by_path(str(path))
    assert old is not None
    time.sleep(0.02)
    make_jpeg(path, color=(220, 220, 10), taken="2025:01:02 03:04:05", model="ILCE-1", size=(1600, 900))
    result = importer.scan_source(source.id)
    assert result.updated == 1 and result.added == 0
    new = lib.photos.get(old.id)
    assert new.taken_at == "2025-01-02 03:04:05"
    assert new.width == 1600 and new.height == 900
    assert new.camera_model == "ILCE-1"
    assert new.thumb_key != old.thumb_key
    assert len(lib.photos.list_all()) == 1


def test_renamed_file_is_relinked_and_keeps_user_data(workdir):
    lib = make_library(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "a.jpg", color=(100, 30, 30))
    b = make_jpeg(photos / "b.jpg", color=(30, 100, 30), taken="2024:07:07 07:07:07")
    importer = Importer(lib)
    collections = Collections(lib)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    pb = lib.photos.get_by_path(str(b))
    assert pb is not None
    collections.set_favorite([pb.id], True)
    collections.set_rating([pb.id], 4)
    tag = collections.create_tag("旅行")
    collections.add_tags([pb.id], [tag.id])
    album = collections.create_album("精选")
    collections.add_to_album(album.id, [pb.id])

    # 改名 + 移动子文件夹（内容不变）
    moved_dir = photos / "2024"
    moved_dir.mkdir()
    moved = moved_dir / "renamed_b.jpg"
    os.replace(b, moved)
    result = importer.scan_source(source.id)
    assert result.relocated == 1 and result.added == 0 and result.missing == 0
    rows = lib.photos.list_all()
    assert len(rows) == 2
    updated = lib.photos.get(pb.id)
    assert updated.path == str(moved) and updated.missing is False
    assert updated.favorite is True and updated.rating == 4
    assert [t.name for t in collections.tags_for_photo(pb.id)] == ["旅行"]
    assert [al.name for al in collections.albums_for_photo(pb.id)] == ["精选"]
    assert lib.photos.get_by_path(str(b)) is None
    assert len(list(photos.rglob("*.jpg"))) == 2


def test_missing_and_reappearing_file(workdir):
    lib = make_library(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "a.jpg", color=(10, 20, 30))
    b = make_jpeg(photos / "b.jpg", color=(40, 50, 60))
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    pa = lib.photos.get_by_path(str(a))
    backup = workdir / "a_backup.jpg"
    os.replace(a, backup)
    result = importer.scan_source(source.id)
    assert result.missing == 1 and result.added == 0
    after = lib.photos.get(pa.id)
    assert after.missing is True
    # 标签在文件缺失时仍然保留
    tag = Collections(lib).create_tag("待整理")
    Collections(lib).add_tags([pa.id], [tag.id])
    # 原路径重新出现：恢复 missing，并保留标签
    os.replace(backup, a)
    result = importer.scan_source(source.id)
    assert result.missing == 0
    restored = lib.photos.get(pa.id)
    assert restored.missing is False
    assert [t.name for t in lib.collections_repo.tags_for_photo(pa.id)] == ["待整理"]


def test_cancelled_scan_does_not_mark_missing(workdir):
    lib = make_library(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    for i in range(4):
        make_jpeg(photos / f"{i}.jpg", color=(20 * i, 60, 90))
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    # 固定上次扫描时间，便于验证取消的扫描不会更新它
    with lib.db.tx() as conn:
        conn.execute("UPDATE sources SET last_scan_at = '2000-01-01 00:00:00' WHERE id = ?", (source.id,))
    # 改掉一个文件并取消扫描
    make_jpeg(photos / "0.jpg", color=(250, 0, 0), taken="2025:05:05 05:05:05")
    state = {"n": 0}

    def cancel():
        state["n"] += 1
        return state["n"] > 2

    result = importer.scan_source(source.id, cancel=cancel)
    assert result.cancelled is True
    # 取消不应把已有照片标成缺失
    assert all(not p.missing for p in lib.photos.list_all())
    # 已取消时 source.last_scan_at 不更新
    assert lib.sources.get(source.id).last_scan_at == "2000-01-01 00:00:00"


def test_register_folder_rules(workdir):
    lib = make_library(workdir)
    root = workdir / "photos"
    child = root / "2024"
    child.mkdir(parents=True)
    importer = Importer(lib)
    src, created = importer.register_folder(str(root))
    assert created
    same, created = importer.register_folder(str(root))
    assert same.id == src.id and not created
    covered, created = importer.register_folder(str(child))
    assert covered.id == src.id and not created
    with pytest.raises(ValueError):
        importer.register_folder(str(workdir))  # 父目录包含已有来源
    with pytest.raises(ValueError):
        importer.register_folder(str(workdir / "missing"))


def test_scan_all_and_error_isolation(workdir):
    lib = make_library(workdir)
    p1 = workdir / "p1"
    p2 = workdir / "p2"
    p1.mkdir()
    p2.mkdir()
    make_jpeg(p1 / "one.jpg", color=(90, 10, 10))
    make_jpeg(p2 / "two.jpg", color=(10, 90, 10))
    importer = Importer(lib)
    importer.register_folder(str(p1))
    importer.register_folder(str(p2))
    total = importer.scan_all()
    assert total.added == 2 and total.errors == []
    assert len(lib.sources.list_all()) == 2
