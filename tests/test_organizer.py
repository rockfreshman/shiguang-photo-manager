from __future__ import annotations

import os

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.domain.models import OrganizeOptions
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.services.maintenance import Maintenance
from photo_manager.services.organizer import Organizer, sanitize_component


def setup_env(workdir):
    paths = AppPaths(workdir / "appdata").ensure()
    lib = Library.open(paths)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "a.jpg", color=(180, 80, 60), taken="2024:05:01 10:20:30")
    b = make_jpeg(photos / "b.jpg", color=(60, 80, 180), taken="2024:06:02 09:00:00")
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    importer.scan_source(source.id)
    ids = {p.filename: p for p in lib.photos.list_all()}
    return lib, Organizer(lib), Collections(lib), Maintenance(lib), photos, ids, a, b


def test_plan_is_preview_only(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    root = workdir / "organized"
    options = OrganizeOptions(root=str(root), folder_scheme="ym", pattern="{date}_{time}_{name}")
    plan = org.build_plan([by_name["a.jpg"].id, by_name["b.jpg"].id], options)
    assert [i.action for i in plan.items] == ["move", "move"]
    assert plan.items[0].new_path == str(root / "2024" / "05" / "2024-05-01_102030_a.jpg")
    assert plan.items[1].new_path == str(root / "2024" / "06" / "2024-06-02_090000_b.jpg")
    # 预览不改动任何文件
    assert a.exists() and b.exists()
    assert not root.exists()
    assert lib.photos.get(by_name["a.jpg"].id).path == str(a)


def test_execute_and_undo_roundtrip_preserves_user_data(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    pa, pb = by_name["a.jpg"], by_name["b.jpg"]
    coll.set_favorite([pa.id], True)
    coll.set_rating([pa.id], 5)
    tag = coll.create_tag("家人")
    coll.add_tags([pa.id], [tag.id])
    album = coll.create_album("2024")
    coll.add_to_album(album.id, [pa.id])
    root = workdir / "organized"
    # 路径变更不影响缩略图缓存键
    key_before = lib.photos.get(pa.id).thumb_key

    plan = org.build_plan([pa.id, pb.id], OrganizeOptions(root=str(root), folder_scheme="ymd", pattern="{date}_{time}_{name}"))
    progress = []
    result = org.execute_plan(plan, progress=lambda c, t, label: progress.append((c, t, label)))
    assert result.moved == 2 and result.failed == [] and result.cancelled is False
    assert result.operation_id is not None
    new_a = root / "2024" / "05" / "01" / "2024-05-01_102030_a.jpg"
    new_b = root / "2024" / "06" / "02" / "2024-06-02_090000_b.jpg"
    assert new_a.exists() and new_b.exists()
    assert not a.exists() and not b.exists()
    assert any(total == 2 for _, total, _ in progress)

    moved_a = lib.photos.get(pa.id)
    assert moved_a.path == str(new_a) and moved_a.filename == new_a.name
    assert moved_a.thumb_key == key_before
    assert moved_a.favorite is True and moved_a.rating == 5
    assert [t.name for t in coll.tags_for_photo(pa.id)] == ["家人"]
    assert [al.name for al in coll.albums_for_photo(pa.id)] == ["2024"]
    # 两个目标路径都不属于任何已登记来源 → source_id 置空
    assert moved_a.source_id is None
    assert org.latest_undo_info() is not None

    undo = org.undo_last()
    assert undo.restored == 2 and undo.failed == [] and undo.nothing_to_undo is False
    assert a.exists() and b.exists() and not new_a.exists() and not new_b.exists()
    restored_a = lib.photos.get(pa.id)
    assert restored_a.path == str(a) and restored_a.filename == "a.jpg"
    assert restored_a.source_id is not None
    assert restored_a.favorite is True and restored_a.rating == 5
    assert [t.name for t in coll.tags_for_photo(pa.id)] == ["家人"]
    assert org.latest_undo_info() is None
    assert org.undo_last().nothing_to_undo is True


def test_folder_scheme_variants(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    pa = by_name["a.jpg"]
    root = str(workdir / "out")
    p_ymd = org.build_plan([pa.id], OrganizeOptions(root=root, folder_scheme="ymd", pattern="{name}"))
    assert p_ymd.items[0].new_path == os.path.join(root, "2024", "05", "01", "a.jpg")
    p_date = org.build_plan([pa.id], OrganizeOptions(root=root, folder_scheme="date", pattern="{date}_{time}_{camera}"))
    assert p_date.items[0].new_path == os.path.join(root, "2024-05-01", "2024-05-01_102030_ILCE-7M4.jpg")
    p_none = org.build_plan([pa.id], OrganizeOptions(root=root, folder_scheme="none", pattern="{name}"))
    assert p_none.items[0].new_path == os.path.join(root, "a.jpg")
    p_unknown = org.build_plan([pa.id], OrganizeOptions(root=root, folder_scheme="ym", pattern="{date}-{bogus}"))
    assert os.path.basename(p_unknown.items[0].new_path) == "2024-05-01-.jpg"
    # 非法字符被替换，文件名末尾的点和空格被去掉
    assert sanitize_component('a<b>c:d"e/f\\g|h?i*j. ') == "a_b_c_d_e_f_g_h_i_j"
    assert sanitize_component("////") == "____"
    assert len(sanitize_component("x" * 300)) <= 120


def test_keep_when_already_at_target(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    pid = by_name["a.jpg"].id
    plan = org.build_plan([pid], OrganizeOptions(root=str(photos), folder_scheme="none", pattern="{name}"))
    assert [i.action for i in plan.items] == ["keep"]
    assert plan.moves == []
    result = org.execute_plan(plan)
    assert result.moved == 0 and result.operation_id is None
    assert a.exists() and lib.photos.get(pid).path == str(a)


def test_auto_suffix_for_duplicate_targets_and_existing_files(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    # 两张不同的照片，相同的拍摄时间与相同文件名
    d1 = photos / "d1"
    d2 = photos / "d2"
    make_jpeg(d1 / "shot.jpg", color=(250, 10, 10), taken="2024:08:08 08:08:08")
    make_jpeg(d2 / "shot.jpg", color=(10, 250, 10), taken="2024:08:08 08:08:08")
    importer = Importer(lib)
    # 新子目录已包含在现有来源中，重新扫描即可
    importer.scan_source(1)
    ids = [p.id for p in lib.photos.list_all() if p.filename == "shot.jpg"]
    assert len(ids) == 2
    root = workdir / "out"
    target_dir = root / "2024" / "08" / "08"
    target_dir.mkdir(parents=True)
    existing = target_dir / "2024-08-08_080808_shot.jpg"
    existing.write_bytes(b"already here")
    plan = org.build_plan(ids, OrganizeOptions(root=str(root), folder_scheme="ymd", pattern="{date}_{time}_{name}"))
    names = sorted(os.path.basename(i.new_path) for i in plan.moves)
    assert names == [
        "2024-08-08_080808_shot_2.jpg",
        "2024-08-08_080808_shot_3.jpg",
    ]
    # 已存在的文件不会被覆盖，也不属于本计划
    assert existing.read_bytes() == b"already here"
    assert len({i.new_path.lower() for i in plan.items}) == 2


def test_missing_file_is_conflict(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    os.remove(a)
    Importer(lib).scan_source(1)
    pid = by_name["a.jpg"].id
    assert lib.photos.get(pid).missing is True
    plan = org.build_plan([pid, by_name["b.jpg"].id], OrganizeOptions(root=str(workdir / "out"), folder_scheme="ym", pattern="{name}"))
    actions = {i.photo_id: i for i in plan.items}
    assert actions[pid].action == "conflict" and "缺失" in actions[pid].reason
    assert actions[by_name["b.jpg"].id].action == "move"
    assert len(plan.moves) == 1 and len(plan.conflicts) == 1


def test_partial_cancel_records_only_moved_items(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    plan = org.build_plan(
        [by_name["a.jpg"].id, by_name["b.jpg"].id],
        OrganizeOptions(root=str(workdir / "out"), folder_scheme="ym", pattern="{name}"),
    )
    counter = {"n": 0}

    def cancel():
        counter["n"] += 1
        return counter["n"] > 1

    result = org.execute_plan(plan, cancel=cancel)
    assert result.cancelled is True and result.moved == 1
    op = org.latest_undo_info()
    assert op is not None and len(op["payload"]) == 1
    undo = org.undo_last()
    assert undo.restored == 1 and undo.failed == []
    assert a.exists() and b.exists()
    assert len(list((workdir / "out").rglob("*.jpg"))) == 0


def test_undo_retry_after_blocked_old_path(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    plan = org.build_plan(
        [by_name["a.jpg"].id, by_name["b.jpg"].id],
        OrganizeOptions(root=str(workdir / "out"), folder_scheme="none", pattern="{name}"),
    )
    res = org.execute_plan(plan)
    assert res.moved == 2
    a.write_bytes(b"blocking file")  # 原位置被占用
    undo = org.undo_last()
    assert undo.restored == 1 and len(undo.failed) == 1
    failed_path, reason = undo.failed[0]
    assert failed_path == str(a) and "占用" in reason
    assert org.latest_undo_info() is not None and len(org.latest_undo_info()["payload"]) == 1
    a.unlink()
    undo2 = org.undo_last()
    assert undo2.restored == 1 and undo2.failed == []
    assert a.exists() and b.exists()
    assert org.latest_undo_info() is None


def test_undo_after_photo_removed_from_library_still_restores_file(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    pid = by_name["a.jpg"].id
    plan = org.build_plan([pid], OrganizeOptions(root=str(workdir / "out"), folder_scheme="none", pattern="{name}"))
    assert org.execute_plan(plan).moved == 1
    assert not a.exists()
    maint.remove_from_library([pid])
    undo = org.undo_last()
    assert undo.restored == 1 and undo.failed == []
    assert a.exists()
    assert lib.photos.get(pid) is None


def test_execute_does_not_overwrite_file_created_after_preview(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    root = workdir / "out"
    plan = org.build_plan(
        [by_name["a.jpg"].id, by_name["b.jpg"].id],
        OrganizeOptions(root=str(root), folder_scheme="none", pattern="{name}"),
    )
    root.mkdir()
    (root / "a.jpg").write_bytes(b"new file appears")
    result = org.execute_plan(plan)
    assert result.moved == 1 and len(result.failed) == 1
    assert result.failed[0][0] == str(a)
    assert a.exists() and not b.exists() and (root / "b.jpg").exists()
    assert (root / "a.jpg").read_bytes() == b"new file appears"
    assert lib.photos.get(by_name["a.jpg"].id).path == str(a)
    assert lib.photos.get(by_name["b.jpg"].id).path == str(root / "b.jpg")


def test_moved_into_registered_source_reassociates_source(workdir):
    lib, org, coll, maint, photos, by_name, a, b = setup_env(workdir)
    other = workdir / "other"
    other.mkdir()
    src2, created = Importer(lib).register_folder(str(other))
    assert created
    pid = by_name["a.jpg"].id
    plan = org.build_plan([pid], OrganizeOptions(root=str(other), folder_scheme="date", pattern="{name}"))
    assert org.execute_plan(plan).moved == 1
    moved = lib.photos.get(pid)
    assert moved.source_id == src2.id
    # 重新扫描新来源不会重复入库，旧来源重新扫描只会把旧位置标记为缺失（已不在旧位置）
    importer = Importer(lib)
    scan2 = importer.scan_source(src2.id)
    assert scan2.added == 0 and scan2.missing == 0
    assert lib.photos.get(pid).path == moved.path
