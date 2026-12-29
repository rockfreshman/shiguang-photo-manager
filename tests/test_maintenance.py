from __future__ import annotations

import os
import shutil

import pytest

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.services.maintenance import Maintenance


def setup_lib(workdir):
    paths = AppPaths(workdir / "appdata").ensure()
    lib = Library.open(paths)
    return lib, Maintenance(lib), Collections(lib), Importer(lib)


def test_find_duplicates_and_keep_recommendation(workdir):
    lib, maint, coll, importer = setup_lib(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    original = make_jpeg(photos / "a_original.jpg", color=(120, 60, 200), taken="2024:05:01 10:00:00")
    copy1 = photos / "b_copy1.jpg"
    copy2 = photos / "c_copy2.jpg"
    shutil.copyfile(original, copy1)
    shutil.copyfile(original, copy2)
    # 与原始文件等大但内容不同的照片：不能被当作重复
    data = bytearray(original.read_bytes())
    data[len(data) // 2] ^= 0xFF
    (photos / "d_same_size_diff_bytes.jpg").write_bytes(bytes(data))
    make_jpeg(photos / "e_unique.jpg", color=(20, 200, 30))
    source, _ = importer.register_folder(str(photos))
    res = importer.scan_source(source.id)
    assert res.added == 5
    by_name = {p.filename: p for p in lib.photos.list_all()}
    coll.set_favorite([by_name["c_copy2.jpg"].id], True)

    progress = []
    groups = maint.find_duplicates(progress=lambda c, t, l: progress.append((c, t, l)))
    assert len(groups) == 1
    group = groups[0]
    assert {p.filename for p in group.photos} == {"a_original.jpg", "b_copy1.jpg", "c_copy2.jpg"}
    # 收藏的副本优先推荐保留
    assert group.photos[0].filename == "c_copy2.jpg"
    assert group.size == original.stat().st_size
    assert any(t == 4 for _, t, _ in progress)
    # 完整哈希已缓存
    for p in group.photos:
        assert lib.photos.get(p.id).hash_full == group.hash_full

    # 给另一张更高评分 → 推荐保留改变
    coll.set_rating([by_name["a_original.jpg"].id], 5)
    groups = maint.find_duplicates()
    assert groups[0].photos[0].filename == "a_original.jpg"
    keeper = groups[0].photos[0]
    remove_ids = [p.id for p in groups[0].photos if p.id != keeper.id]
    assert len(remove_ids) == 2
    assert maint.remove_from_library(remove_ids) == 2
    # 仅移除记录，磁盘原文件仍在
    assert original.exists() and copy1.exists() and copy2.exists()
    assert maint.find_duplicates() == []
    remaining = lib.photos.list_all()
    assert len(remaining) == 3
    assert all(not p.missing for p in remaining)


def test_duplicates_exclude_missing_and_support_cancel(workdir):
    lib, maint, coll, importer = setup_lib(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "a.jpg", color=(10, 20, 30))
    b = photos / "b.jpg"
    shutil.copyfile(a, b)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    assert len(maint.find_duplicates()[0].photos) == 2
    os.remove(b)
    importer.scan_source(source.id)
    assert maint.find_duplicates() == []
    # 取消：返回空列表
    shutil.copyfile(a, b)
    importer.scan_source(source.id)
    assert len(maint.find_duplicates()) == 1
    assert maint.find_duplicates(cancel=lambda: True) == []


def test_relink_single_missing_photo(workdir):
    lib, maint, coll, importer = setup_lib(workdir)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "a.jpg", color=(120, 60, 200), taken="2024:05:01 10:00:00")
    b = make_jpeg(photos / "b.jpg", color=(20, 160, 80))
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    pa = lib.photos.get_by_path(str(a))
    tag = coll.create_tag("待整理")
    coll.add_tags([pa.id], [tag.id])
    new_home = workdir / "elsewhere"
    new_home.mkdir()
    moved = new_home / "renamed_a.jpg"
    os.replace(a, moved)
    importer.scan_source(source.id)
    assert lib.photos.get(pa.id).missing is True

    updated = maint.relink_photo(pa.id, str(moved))
    assert updated.id == pa.id and updated.missing is False
    assert updated.path == str(moved) and updated.filename == "renamed_a.jpg"
    assert updated.taken_at == "2024-05-01 10:00:00"
    assert updated.camera_model == "ILCE-7M4"
    assert updated.thumb_key is not None
    assert [t.name for t in coll.tags_for_photo(pa.id)] == ["待整理"]
    assert maint.relink_photo(pa.id, str(moved)).id == pa.id  # 重复调用仍指向同一文件

    with pytest.raises(ValueError):
        maint.relink_photo(pa.id, str(b))  # 已在库中的其他照片
    with pytest.raises(ValueError):
        maint.relink_photo(pa.id, str(workdir / "nope.jpg"))
    txt = workdir / "note.txt"
    txt.write_text("hello")
    with pytest.raises(ValueError):
        maint.relink_photo(pa.id, str(txt))


def test_relink_missing_folder_batch(workdir):
    lib, maint, coll, importer = setup_lib(workdir)
    photos = workdir / "photos"
    sub1 = photos / "day1"
    sub2 = photos / "day2"
    sub1.mkdir(parents=True)
    sub2.mkdir(parents=True)
    make_jpeg(sub1 / "a.jpg", color=(130, 20, 20), taken="2024:05:01 10:00:00")
    make_jpeg(sub2 / "b.jpg", color=(20, 130, 20), taken="2024:05:02 11:00:00")
    make_jpeg(sub2 / "c.jpg", color=(20, 20, 130), taken="2024:05:03 12:00:00")
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    # 整个文件夹搬家，且 c.jpg 丢失
    new_root = workdir / "photos_on_new_drive"
    shutil.move(str(photos), str(new_root))
    (new_root / "day2" / "c.jpg").unlink()
    rescan = importer.scan_source(source.id)
    assert rescan.missing == 3
    recovered, errors = maint.relink_missing_folder(str(new_root), source_id=source.id)
    assert recovered == 2 and len(errors) == 1 and "c.jpg" in errors[0]
    rows = {p.filename: p for p in lib.photos.list_all()}
    assert rows["a.jpg"].missing is False and rows["a.jpg"].path == str(new_root / "day1" / "a.jpg")
    assert rows["b.jpg"].missing is False and rows["b.jpg"].path == str(new_root / "day2" / "b.jpg")
    assert rows["c.jpg"].missing is True
    with pytest.raises(ValueError):
        maint.relink_missing_folder(str(workdir / "no_such_folder"), source_id=source.id)
    # 把新位置登记为来源后，已有记录不会重复入库，并归属于新来源
    new_source, created = importer.register_folder(str(new_root))
    assert created
    scan_new = importer.scan_source(new_source.id)
    assert scan_new.added == 0 and scan_new.skipped == 2 and scan_new.errors == []
    rows = {p.filename: p for p in lib.photos.list_all()}
    assert rows["a.jpg"].source_id == new_source.id and rows["b.jpg"].source_id == new_source.id
    assert len(lib.photos.list_all()) == 3
