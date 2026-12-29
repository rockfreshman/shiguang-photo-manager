"""文件系统辅助函数（不含任何业务逻辑）。"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_path(path: str) -> str:
    """转成规范的绝对路径，用于入库与比较。"""
    return os.path.abspath(os.path.normpath(os.path.expanduser(path)))


def path_key(path: str) -> str:
    """用于大小写不敏感比较的键（Windows 上大小写不敏感）。"""
    return os.path.normcase(normalize_path(path))


def is_same_or_subpath(child: str, parent: str) -> bool:
    c = path_key(child)
    p = path_key(parent)
    if c == p:
        return True
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:  # 不同盘符
        return False


def is_strict_subpath(child: str, parent: str) -> bool:
    return path_key(child) != path_key(parent) and is_same_or_subpath(child, parent)


def containing_root(path: str, roots: list[str]) -> str | None:
    """返回包含 path 的最具体（最长）的根目录。"""
    best: str | None = None
    for root in roots:
        if is_same_or_subpath(path, root):
            if best is None or len(root) > len(best):
                best = root
    return best


def est_join(root: str, *parts: str) -> str:
    return os.path.join(root, *parts)


def reveal_in_explorer(path: str) -> None:
    """在资源管理器中定位文件；文件不存在时打开其所在目录。"""
    try:
        if sys.platform.startswith("win"):
            if os.path.exists(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                folder = os.path.dirname(path)
                if os.path.isdir(folder):
                    os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except Exception:
        pass


def open_with_default(path: str) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def open_folder(path: str) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass
