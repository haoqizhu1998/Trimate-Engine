"""Browser-only session state. No private fields or credentials in static assets."""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from athlete_growth.adapters.ai.deepseek import DEFAULT_MODEL, DeepSeekProvider
from athlete_growth.adapters.storage import ProfileRegistry, VaultLayout
from athlete_growth.interfaces.web import coach, records
from athlete_growth.interfaces.web.tracks import TrackIndex
from athlete_growth.interfaces.web.workbench import Workbench
from athlete_growth.ports.model_provider import ModelRequest


class Problem(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _credential(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[!-~]{12,512}", value.strip()):
        raise Problem("请输入完整的 DeepSeek API Key，不能包含空格。")
    return value.strip()


class WebApp:
    def __init__(self, home: Path, maps_dir: Path | None = None):
        self.home = home.resolve()
        self.registry = ProfileRegistry(self.home / "config.toml")
        self.subject = self.registry.default_profile_id()
        if not self.subject:
            raise Problem("请先初始化 Trimate 本机档案。")
        layout = VaultLayout(self.home, self.subject)
        if not layout.database_file.is_file():
            raise Problem("找不到当前档案的数据库。请核对私有目录或从备份恢复，未新建档案。")
        self.maps_dir = maps_dir.expanduser().resolve() if maps_dir else layout.reports
        self.secret_dir = layout.profile_root / "secrets"
        self.key_file = self.secret_dir / "web-deepseek.key"
        self.tracks = TrackIndex(self.home)
        self.workbench = Workbench(self.home)
        self.access = secrets.token_urlsafe(32)
        self._key = ""
        self._lock = threading.RLock()
        self._busy = threading.Lock()
        self._previews: dict[str, tuple[float, str, str, ModelRequest]] = {}
        self._cache: deque[tuple[ModelRequest, dict[str, object]]] = deque(maxlen=20)

    def check_profile(self) -> None:
        if self.registry.default_profile_id() != self.subject:
            raise Problem("档案已切换，请重启网页服务。", 409)

    def cartography_file(self) -> Path | None:
        path = self.maps_dir / "running-map.html"
        if (not path.is_symlink() and path.is_file()
                and path.resolve().parent == self.maps_dir
                and 0 < path.stat().st_size <= 64 * 1024 * 1024):
            return path
        return None

    def _current(self) -> tuple[str, str]:
        if self._key:
            return self._key, "session"
        if os.environ.get("DEEPSEEK_API_KEY"):
            return os.environ["DEEPSEEK_API_KEY"].strip(), "environment"
        if self.key_file.exists():
            if (self.key_file.is_symlink() or self.secret_dir.is_symlink()
                    or self.key_file.stat().st_size > 1024
                    or (os.name == "posix" and self.key_file.stat().st_mode & 0o077)):
                return "", "unsafe"
            return self.key_file.read_text(encoding="utf-8").strip(), "file"
        return "", "none"

    def status(self) -> dict[str, object]:
        with self._lock:
            key, source = self._current()
            return {
                "configured": bool(key), "source": source, "model": DEFAULT_MODEL,
                "saved": self.key_file.is_file(),
            }

    def configure(self, body: dict[str, Any]) -> dict[str, object]:
        with self._lock:
            if self._busy.locked():
                raise Problem("分析正在进行，请稍后再更改密钥。", 409)
            action = body.get("action")
            if action == "clear":
                if self.secret_dir.is_symlink() or self.key_file.is_symlink():
                    raise Problem("密钥路径异常，请检查本机设置。")
                self.key_file.unlink(missing_ok=True)
                self._key = ""
            elif action == "session":
                self._key = _credential(body.get("key"))
            elif action == "save":
                key = _credential(body.get("key"))
                if any((p / ".git").exists() for p in self.key_file.resolve().parents):
                    raise Problem("档案位于代码仓内，请选仅本次运行使用。")
                if os.environ.get("DEEPSEEK_API_KEY"):
                    raise Problem("已使用环境变量。可选择仅本次使用，或移除环境变量再保存。")
                if self.secret_dir.is_symlink() or self.key_file.is_symlink():
                    raise Problem("密钥路径异常，不能保存。")
                self.secret_dir.mkdir(mode=0o700, exist_ok=True)
                with NamedTemporaryFile(dir=self.secret_dir, delete=False) as tmp:
                    tmp.write(key.encode("ascii"))
                try:
                    os.replace(tmp.name, self.key_file)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
                self._key = ""
            else:
                raise Problem("请选择密钥使用方式。")
            self._previews.clear()
            self._cache.clear()
            return self.status()

    def _request(self, record_id: str, question: str) -> ModelRequest:
        report = records.dashboard(self.home)
        detail = records.session(self.home, record_id) if record_id else None
        self.check_profile()
        return coach.build_request(report, detail, question)

    def _cached(self, req: ModelRequest) -> dict[str, object] | None:
        for previous, answer in self._cache:
            if previous == req:
                return dict(answer, cached=True)
        return None

    def preview(self, body: dict[str, Any]) -> dict[str, object]:
        question, record_id = body.get("question", ""), body.get("id", "")
        if (not isinstance(question, str) or len(question) > 500
                or not isinstance(record_id, str) or len(record_id) > 150):
            raise Problem("问题限 500 字，请检查所选活动。")
        key, _ = self._current()
        if (key and key in question) or re.search(r"\bsk-[A-Za-z0-9_-]{12,}", question):
            raise Problem("问题中疑似含有密钥，请移除后重试。")
        req = self._request(record_id, question)
        if req.risk_level == "high":
            raise Problem("当前有高风险提示，请以本机安全提示为准。本次不调用外部模型。")
        if not req.evidence_ids:
            raise Problem("还没有足够的训练数据可供解读，本次未调用外部模型。")
        token = secrets.token_urlsafe(24)
        with self._lock:
            if answer := self._cached(req):
                return answer
            now = time.monotonic()
            self._previews = {k: p for k, p in self._previews.items() if p[0] > now}
            if len(self._previews) >= 8:
                self._previews.pop(next(iter(self._previews)))
            self._previews[token] = (now + 300, record_id, question, req)
        return {
            "token": token, "model": DEFAULT_MODEL, "data": json.loads(req.user),
            "system": req.system, "max_tokens": req.max_output_tokens,
        }

    def send(self, body: dict[str, Any]) -> dict[str, object]:
        if body.get("consent") is not True or not isinstance(body.get("token"), str):
            raise Problem("请先确认当前预览。", 403)
        if not self._busy.acquire(blocking=False):
            raise Problem("已有分析正在处理，请勿重复发送。", 409)
        try:
            with self._lock:
                item = self._previews.pop(body["token"], None)
                if not item or item[0] <= time.monotonic():
                    raise Problem("预览已失效，请重新预览。", 409)
                _, rid, question, req = item
                key, _ = self._current()
            if not key:
                raise Problem("请先在本机设置 DeepSeek API Key。")
            if self._request(rid, question) != req:
                raise Problem("数据已变化，请核对新预览后再发送。", 409)
            if answer := self._cached(req):
                return answer
            response = coach.generate(DeepSeekProvider(api_key=_credential(key)), req, consent=True)
            if response.provider == "offline-rules":
                raise Problem("本次只保留本机分析。请检查数据、费用上限或模型连接。", 422)
            result: dict[str, object] = {
                "text": response.text, "model": response.model, "cached": False,
                "usage": response.data.get("usage", {}),
            }
            self._cache.append((req, result))
            return result
        finally:
            self._busy.release()
