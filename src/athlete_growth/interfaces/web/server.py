"""Single-athlete loopback server. Only explicit, single-use sends can call a model."""
from __future__ import annotations

import json
import secrets
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from athlete_growth.adapters.ai.deepseek import DeepSeekError
from athlete_growth.application.plan.calendar import SeasonConflict
from athlete_growth.application.plan.calendar_inputs import SeasonError
from athlete_growth.interfaces.host.planning import season
from athlete_growth.interfaces.web import geography, personal, progress, records, wellness
from athlete_growth.interfaces.web.api import Problem, WebApp
from athlete_growth.interfaces.web.onboarding import Welcome, open_app
from athlete_growth.interfaces.web.workbench import WorkbenchError

STATIC = Path(__file__).with_name("static")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/theme.css": ("theme.css", "text/css"),
}
for module in ("explorer", "progress", "calendar", "fields", "workbench", "studio", "history",
               "journey", "season"):
    ASSETS[f"/{module}.js"] = (f"{module}.js", "text/javascript")
    ASSETS[f"/{module}.css"] = (f"{module}.css", "text/css")
MAX_BODY = 65536


class LocalServer(ThreadingHTTPServer):
    def __init__(self, app: WebApp | Welcome, port: int = 0):
        self.app = app
        self.setup_lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.authority}"

    def handle_error(self, request, client_address) -> None:
        # Never log requests, private paths, model responses or connection errors.
        pass


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    @property
    def local(self) -> LocalServer:
        assert isinstance(self.server, LocalServer)
        return self.server

    def log_message(self, format, *args) -> None:
        pass

    def _reply(self, code: int, value: object, kind: str = "application/json") -> None:
        content = value if isinstance(value, bytes) else json.dumps(
            value, ensure_ascii=False, allow_nan=False,
        ).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self' 'nonce-" + self.nonce + "'; "
            "connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(content)

    def _authorize(self, post: bool) -> None:
        if self.headers.get_all("Host") != [self.local.authority]:
            raise Problem("只允许本机访问。", 403)
        origin = self.headers.get("Origin")
        if (origin or post) and origin != self.local.origin:
            raise Problem("请求来源无效。", 403)
        if post or self.path not in ASSETS:
            value = self.headers.get("X-Trimate-Session", "")
            if not value.isascii() or not secrets.compare_digest(value, self.local.app.access):
                raise Problem("请从本机启动器重新打开 Trimate。", 401)
            self.local.app.check_profile()

    def _get(self) -> None:
        if self.path in ASSETS:
            name, kind = ASSETS[self.path]
            content = (STATIC / name).read_bytes()
            if name == "index.html":
                content = content.replace(b"__NONCE__", self.nonce.encode())
            return self._reply(200, content, kind)
        app = self.local.app
        url = urlsplit(self.path)
        if isinstance(app, Welcome):
            if self.path == "/api/status":
                return self._reply(200, {"setup": True})
            raise Problem("请先创建本机档案。", 409)
        if self.path == "/api/status":
            return self._reply(200, app.status())
        if self.path == "/api/season":
            result = season(app.home, subject=app.subject)
            app.check_profile()
            return self._reply(200, result)
        if self.path == "/api/revision":
            revision = records.revision(app.home)
            app.check_profile()
            return self._reply(200, {"revision": revision})
        if self.path == "/api/dashboard":
            report = records.dashboard(app.home, all_history=True)
            app.check_profile()
            return self._reply(200, report)
        if url.path == "/api/route-peers":
            from athlete_growth.interfaces.web.route_peers import compare

            rid = parse_qs(url.query).get("id", [""])[0]
            if not rid or len(rid) > 150:
                raise Problem("请选择有效的跑步记录。")
            peers = compare(app.tracks, rid)
            app.check_profile()
            return self._reply(200, peers)
        if url.path == "/api/session":
            rid = parse_qs(url.query).get("id", [""])[0]
            if not rid or len(rid) > 150:
                raise Problem("活动编号无效。")
            data = records.session(app.home, rid)
            app.check_profile()
            return self._reply(200, data)
        if self.path == "/api/personal":
            report = personal.overview(app.home)
            app.check_profile()
            return self._reply(200, report)
        if self.path == "/api/wellness":
            report = wellness.observations(app.home)
            app.check_profile()
            return self._reply(200, report)
        if self.path == "/api/progress":
            report = progress.overview(app.home)
            app.check_profile()
            return self._reply(200, report)
        if self.path == "/api/tracks/version":
            version = app.tracks.version()
            app.check_profile()
            return self._reply(200, {"version": version})
        if self.path == "/api/tracks":
            snapshot = app.tracks.snapshot()
            app.check_profile()
            return self._reply(200, snapshot)
        if self.path == "/api/basemap":
            return self._reply(200, geography.basemap(app.cartography_file()))
        if self.path == "/api/catalog":
            return self._reply(200, app.workbench.catalog())
        raise Problem("内容不存在。", 404)

    def _post(self) -> None:
        app = self.local.app
        if self.headers.get_content_type() != "application/json":
            raise Problem("只接受 JSON。", 415)
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_BODY or self.headers.get("Transfer-Encoding"):
            raise Problem("请求大小无效。", 413)
        body: Any = json.loads(self.rfile.read(size))
        if not isinstance(body, dict):
            raise Problem("请求格式无效。")
        if self.path == "/api/setup":
            with self.local.setup_lock:
                if not isinstance(app, Welcome) or app is not self.local.app:
                    raise Problem("已有档案，请刷新页面。", 409)
                self.local.app = app.create(body)
            return self._reply(200, {"created": True})
        if isinstance(app, Welcome):
            raise Problem("请先创建本机档案。", 409)
        if self.path == "/api/season":
            result = season(app.home, body, subject=app.subject)
            app.check_profile()
            return self._reply(200, result)
        operations = {
            "/api/workbench": app.workbench.run,
            "/api/key": app.configure,
            "/api/preview": app.preview,
            "/api/analyze": app.send,
        }
        if self.path not in operations:
            raise Problem("未知操作。", 404)
        self._reply(200, operations[self.path](body))

    def _dispatch(self, post: bool) -> None:
        self.nonce = secrets.token_urlsafe(20)
        try:
            self._authorize(post)
            if post:
                self._post()
            else:
                self._get()
        except Problem as err:
            self._reply(err.status, {"error": str(err)})
        except SeasonConflict as err:
            self._reply(409, {"error": str(err)})
        except (SeasonError, WorkbenchError) as err:
            self._reply(400, {"error": str(err)})
        except DeepSeekError as err:
            self._reply(502, {"error": str(err)})
        except (KeyError, ValueError, TypeError):
            self._reply(400, {"error": "请检查输入，或刷新后重新选择活动。"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self._reply(500, {"error": "本机处理未完成，请确认当前档案和数据可用。"})

    def do_GET(self) -> None:
        self._dispatch(False)

    def do_POST(self) -> None:
        self._dispatch(True)


def serve(home: Path, *, port: int, launch: bool, maps_dir: Path | None) -> int:
    if not 0 <= port <= 65535:
        print("端口需在 0 到 65535 之间。", file=sys.stderr)
        return 1
    try:
        app = open_app(home, maps_dir)
        with LocalServer(app, port) as server, tempfile.TemporaryDirectory(
            prefix="Trimate-"
        ) as private:
            # The fragment stays in the browser. app.js removes it from the URL on load.
            url = server.origin + "/#" + app.access
            start = Path(private, "Trimate.html")
            start.write_text(
                '<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
                '<title>Trimate</title><meta http-equiv="refresh" content="0;url='
                + url + '"><a href="' + url + '">打开本机 Trimate</a>', encoding="utf-8",
            )
            start.chmod(0o600)
            print(f"Trimate 本机入口 {start}（仅本次启动有效，请勿分享）", flush=True)
            print("在此窗口按 Ctrl+C 停止。", flush=True)
            if launch:
                webbrowser.open(start.as_uri())
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except Problem as err:
        print(str(err), file=sys.stderr)
        return 1
    except OSError:
        print("本机服务无法启动，请检查端口和本机目录权限。", file=sys.stderr)
        return 1
    return 0
