"""Compare the local Web installation with this ZIP without loading user state."""

import os
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from zipfile import ZipFile


def status(wheel: Path, cli: Path) -> str:
    bundled = tuple(map(int, wheel.name.split("-")[1].split(".")))
    try:
        engine = distribution("athlete-growth")
    except PackageNotFoundError:
        return "install"

    installed = tuple(map(int, engine.version.split(".")))
    has_cli = cli.is_file() and os.access(cli, os.X_OK)
    if installed > bundled:
        if not has_cli:
            raise SystemExit("本机已有较新版本，缺少启动文件。请用较新版本安装包修复。")
        return "ready"
    if installed < bundled or not has_cli:
        return "install"

    # Some older builds shared an engine version but shipped different UI files.
    # Compare actual bytes, including missing files, without importing the app.
    prefix = "athlete_growth/interfaces/web/"
    with ZipFile(wheel) as archive:
        members = [
            name for name in archive.namelist()
            if name.startswith(prefix) and not name.endswith("/")
        ]
        if prefix + "static/index.html" not in members:
            raise SystemExit("安装包缺少网页文件，请重新下载并完整解压。")
        for name in members:
            if ".." in Path(name).parts:
                raise SystemExit("安装包路径异常。")
            path = engine.locate_file(name)
            if not path.is_file() or path.read_bytes() != archive.read(name):
                return "install"
    return "ready"


if __name__ == "__main__":
    print(status(Path(sys.argv[1]), Path(sys.argv[2])))
