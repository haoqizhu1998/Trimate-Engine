"""First launch of an empty local vault. No device, model or data access."""

import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage import (
    ProfileRegistry,
    SQLiteAthleteProfileRepository,
    VaultLayout,
)
from athlete_growth.application import initialize_profile
from athlete_growth.interfaces.web.api import Problem, WebApp


class Welcome:
    subject = None

    def __init__(self, home: Path, maps_dir: Path | None):
        if home.name in ("", ".", "..") or home.is_symlink() or home.is_junction():
            raise Problem("请指定独立的本机私有目录，未创建档案。", 409)
        self.home = home.parent.resolve() / home.name
        self.maps_dir = maps_dir
        self.access = secrets.token_urlsafe(32)
        self.check_profile()

    def check_profile(self) -> None:
        home = self.home
        if (home.is_symlink() or home.is_junction() or home.resolve() != home
                or (home.exists() and (not home.is_dir() or any(home.iterdir())))
                or any((directory / ".git").exists() for directory in (home, *home.parents))):
            raise Problem("此目录已有内容或位于代码仓内。请核对私有目录并重启，未创建档案。", 409)

    def create(self, body: dict) -> WebApp:
        name, zone = body.get("name"), body.get("timezone")
        if (set(body) != {"name", "timezone", "consent"} or body["consent"] is not True
                or not isinstance(name, str) or not 1 <= len(name.strip()) <= 48
                or not name.isprintable() or not isinstance(zone, str)
                or not zone.isascii() or not 1 <= len(zone) <= 80):
            raise Problem("请检查昵称和时区，核对后再创建档案。")
        self.check_profile()
        self.home.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Stage privately on the same filesystem. A failed validation publishes nothing.
        with TemporaryDirectory(dir=self.home.parent) as temp:
            staged = Path(temp) / "vault"

            def repository(owner: str) -> SQLiteAthleteProfileRepository:
                layout = VaultLayout(staged, owner)
                layout.ensure()
                return SQLiteAthleteProfileRepository(layout.database_file)

            try:
                profile = initialize_profile(
                    display_name=name.strip(), timezone_name=zone, unit_system="metric",
                    registry=ProfileRegistry(staged / "config.toml"), repository_factory=repository,
                )
            except ValueError as exc:
                raise Problem("时区无法识别，请选择有效时区。") from exc
            self.check_profile()
            if os.name == "nt" and self.home.exists():
                # Windows cannot rename a directory onto an empty directory.
                # Each child is new, and the registry is published last.
                for item in sorted(staged.iterdir(), key=lambda p: p.name == "config.toml"):
                    item.rename(self.home / item.name)
            else:
                # The OS rejects replacement of a non-empty destination folder.
                staged.rename(self.home)
        app = WebApp(self.home, self.maps_dir)
        if app.subject != profile.athlete_id:
            raise Problem("档案已变化，请重启后核对。", 409)
        app.access = self.access
        return app


def open_app(home: Path, maps_dir: Path | None) -> Welcome | WebApp:
    if not (home / "config.toml").exists():
        return Welcome(home, maps_dir)
    try:
        return WebApp(home, maps_dir)
    except ValueError as exc:
        raise Problem("本机档案配置无法读取，请核对私有目录或从备份恢复。") from exc
