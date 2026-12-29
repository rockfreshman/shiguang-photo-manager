from __future__ import annotations

import os
import time

from helpers import make_jpeg

from photo_manager.domain import rules
from photo_manager.core.metadata import extract_metadata


def test_jpeg_exif_fields(workdir):
    path = make_jpeg(workdir / "DSC00001.JPG")
    meta = extract_metadata(str(path))
    assert meta.taken_at == "2024-05-01 10:20:30"
    assert meta.camera_make == "Sony"
    assert meta.camera_model == "ILCE-7M4"
    assert meta.lens == "FE 24-70mm F2.8 GM II"
    assert meta.aperture == 2.8
    assert meta.iso == 100
    assert meta.focal_length == 50.0
    assert meta.shutter == "1/250 s"
    assert meta.width == 1200 and meta.height == 800
    assert meta.orientation == 1


def test_jpeg_orientation_swaps_display_dimensions(workdir):
    path = make_jpeg(workdir / "portrait.jpg", orientation=6)
    meta = extract_metadata(str(path))
    assert meta.orientation == 6
    assert meta.width == 800 and meta.height == 1200


def test_jpeg_without_exif_falls_back_to_mtime(workdir):
    path = make_jpeg(workdir / "plain.jpg", exif=False)
    old = time.mktime((2021, 3, 4, 5, 6, 7, 0, 0, -1))
    os.utime(path, (old, old))
    meta = extract_metadata(str(path))
    assert meta.taken_at == "2021-03-04 05:06:07"
    assert meta.width == 1200 and meta.height == 800
    assert meta.camera_model is None
    # 无 EXIF 时各个格式化函数不应崩溃
    assert rules.format_aperture(meta.aperture) == "—"
    assert rules.format_shutter(None) == "—"
    assert rules.format_camera(None, None) == "—"


def test_missing_or_corrupt_file_does_not_raise(workdir):
    bad = workdir / "broken.jpg"
    bad.write_bytes(b"not a real jpeg")
    meta = extract_metadata(str(bad))
    assert meta.taken_at is not None
    assert meta.width is None


def test_rules_formatting():
    assert rules.format_shutter(2.0) == "2 s"
    assert rules.format_shutter(1 / 60) == "1/60 s"
    assert rules.format_aperture(2.8) == "f/2.8"
    assert rules.format_aperture(4.0) == "f/4"
    assert rules.format_focal(50.0) == "50 mm"
    assert rules.format_iso(400) == "ISO 400"
    assert rules.format_camera("Sony", "ILCE-7M4") == "Sony ILCE-7M4"
    assert rules.format_camera("Canon", "Canon EOS R5") == "Canon EOS R5"
    assert rules.format_bytes(1536) == "1.5 KB"
    assert rules.badge_text("arw") == "ARW"
    assert rules.badge_text("JPG") == "JPG"
    assert rules.format_kind("cr3") == "raw"
    assert rules.format_kind("jpeg") == "jpeg"
    assert rules.format_kind("heic") == "other"
    assert rules.format_dimensions(6000, 4000) == "6000 × 4000（24.0 MP）"
