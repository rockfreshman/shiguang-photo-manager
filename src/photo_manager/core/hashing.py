"""文件指纹：fast 用于识别改名/移动，full 用于查找完全重复。"""
from __future__ import annotations

import hashlib
import os
from typing import Callable

SAMPLE = 64 * 1024
CHUNK = 1024 * 1024


def hash_fast(path: str) -> str:
    """大小 + 头/中/尾各 64KB 的 BLAKE2b 指纹（16 字节十六进制）。"""
    size = os.path.getsize(path)
    h = hashlib.blake2b(digest_size=16)
    h.update(str(size).encode("ascii"))
    with open(path, "rb") as f:
        if size <= SAMPLE * 3:
            h.update(f.read())
        else:
            h.update(f.read(SAMPLE))
            f.seek(size // 2)
            h.update(f.read(SAMPLE))
            f.seek(size - SAMPLE)
            h.update(f.read(SAMPLE))
    return h.hexdigest()


def hash_full(
    path: str,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> str | None:
    """完整内容的 BLAKE2b 哈希。被取消时返回 None。"""
    size = os.path.getsize(path)
    h = hashlib.blake2b(digest_size=16)
    done = 0
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel():
                return None
            chunk = f.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, size)
    return h.hexdigest()
