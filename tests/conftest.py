from __future__ import annotations

import os
import shutil
import sys
import uuid
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def workdir():
    """项目目录内的临时工作区（避免系统临时目录的权限限制）。"""
    base = ROOT / ".tmp" / "test-runs" / uuid.uuid4().hex[:10]
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)
