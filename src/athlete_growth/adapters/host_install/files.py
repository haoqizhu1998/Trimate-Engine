"""Preflight, atomically replace and roll back a bounded set of local files."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path


def read_regular(path: Path) -> bytes | None:
    # Resolve no user-controlled symlinks, including existing parent folders.
    for current in (path, *path.parents):
        if current.is_symlink():
            raise ValueError("安装目标包含符号链接，原配置已保留")
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode) or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("安装目标不是受支持的普通文件，原配置已保留")
    return path.read_bytes()


def replace_file(path: Path, content: bytes | None) -> None:
    if content is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".trimate-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        Path(temporary).unlink(missing_ok=True)


class FilePlan:
    def __init__(self) -> None:
        self.changes: dict[Path, tuple[bytes | None, bytes | None]] = {}

    def add(self, path: Path, content: bytes | None, *, backup: bool = False) -> None:
        original = read_regular(path)
        if original == content:
            return
        if path in self.changes:
            raise ValueError("duplicate installation target")
        if backup and original is not None:
            saved = path.with_name(path.name + ".trimate.bak")
            if read_regular(saved) is None:
                self.add(saved, original)
        self.changes[path] = (original, content)

    def commit(self) -> int:
        # Fail before the first write if any target changed after preparation.
        for path, (original, _) in self.changes.items():
            if read_regular(path) != original:
                raise RuntimeError("配置已被其他程序修改，请重新运行安装")
        written: list[Path] = []
        try:
            for path, (original, content) in self.changes.items():
                if read_regular(path) != original:
                    raise RuntimeError("配置发生并发修改，请重新运行安装")
                written.append(path)
                replace_file(path, content)
        except (OSError, RuntimeError, ValueError):
            for path in reversed(written):
                replace_file(path, self.changes[path][0])
            raise
        return len(written)
