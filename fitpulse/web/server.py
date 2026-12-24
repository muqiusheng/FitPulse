"""FitPulse 本地 HTTP 服务：同时提供 JSON API 与前端静态资源。"""

from __future__ import annotations

import json
import mimetypes
import threading
from collections.abc import Callable
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from fitpulse.accounts import AccountManager
from fitpulse.services.export import ExportPayload

from .api import FitPulseApiApp

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

# 补充 Windows 注册表可能缺失的现代前端 MIME 类型（尤其 ES Module .js）
_EXTRA_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
}


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _EXTRA_MIME_TYPES:
        return _EXTRA_MIME_TYPES[ext]
    mime, _ = mimetypes.guess_type(str(path))
    return mime or "application/octet-stream"


class FitPulseWebServer:
    """内嵌式多线程本地 Web 服务，供 QWebEngineView 与独立浏览器共用。"""

    def __init__(
        self,
        account_manager: AccountManager | None = None,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        today_fn: Callable[[], date] = date.today,
        assets_dir: Path | None = None,
        export_opener: Callable[[Path], None] | None = None,
    ) -> None:
        self._accounts = account_manager or AccountManager()
        self._api = FitPulseApiApp(self._accounts, today_fn=today_fn, export_opener=export_opener)
        self._host = host
        self._requested_port = port
        self._assets_dir = (assets_dir or ASSETS_DIR).resolve()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def api(self) -> FitPulseApiApp:
        return self._api

    @property
    def port(self) -> int:
        if self._httpd is None:
            return self._requested_port
        return int(self._httpd.server_address[1])

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self.port}"

    def _build_handler_cls(self) -> type[BaseHTTPRequestHandler]:
        api = self._api
        assets_dir = self._assets_dir

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # 桌面壳模式下静默访问日志，避免控制台刷屏
                return

            def _send_bytes(
                self,
                status: int,
                data: bytes,
                content_type: str,
                *,
                cache_control: str = "no-store",
                disposition: str | None = None,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", cache_control)
                self.send_header("X-Content-Type-Options", "nosniff")
                if disposition is not None:
                    self.send_header("Content-Disposition", disposition)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self._send_bytes(status, raw, "application/json; charset=utf-8")

            def _read_json_body(self) -> tuple[dict[str, Any] | None, str | None]:
                length_raw = self.headers.get("Content-Length", "0")
                try:
                    length = int(length_raw)
                except ValueError:
                    return None, "请求体长度头无效"
                if length <= 0:
                    return {}, None
                if length > 2 * 1024 * 1024:
                    return None, "请求体体积超过限制"
                raw = self.rfile.read(length)
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return None, "请求体不是有效的 JSON 格式"
                if not isinstance(parsed, dict):
                    return None, "请求体必须为 JSON 对象"
                return parsed, None

            def _serve_static(self, req_path: str) -> None:
                clean = unquote(req_path).lstrip("/")
                if not clean:
                    clean = "index.html"
                candidate = (assets_dir / clean).resolve()
                # 防路径穿越，严格限制在 assets 目录内
                try:
                    candidate.relative_to(assets_dir)
                except ValueError:
                    self._send_bytes(403, b"Forbidden", "text/plain; charset=utf-8")
                    return

                if candidate.is_dir():
                    candidate = candidate / "index.html"
                if not candidate.is_file():
                    # SPA 路径回退到 index.html（非资源后缀）
                    if "." not in Path(clean).name:
                        fallback = assets_dir / "index.html"
                        if fallback.is_file():
                            self._send_bytes(200, fallback.read_bytes(), _guess_mime(fallback))
                            return
                    self._send_bytes(404, b"Not Found", "text/plain; charset=utf-8")
                    return

                cache_ctrl = (
                    "public, max-age=86400"
                    if candidate.suffix.lower() in {".woff2", ".woff", ".ttf"}
                    else "no-store"
                )
                self._send_bytes(200, candidate.read_bytes(), _guess_mime(candidate), cache_control=cache_ctrl)

            def _handle_any(self, method: str) -> None:
                parsed = urlparse(self.path)
                req_path = parsed.path

                if req_path.startswith("/api/"):
                    body: dict[str, Any] = {}
                    if method in ("POST", "PUT", "PATCH"):
                        parsed_body, err = self._read_json_body()
                        if err is not None:
                            self._send_json(
                                400,
                                {"error": {"code": "INVALID_INPUT", "message": err, "field": None}},
                            )
                            return
                        assert parsed_body is not None
                        body = parsed_body
                    query = parse_qs(parsed.query, keep_blank_values=req_path.rstrip("/") == "/api/export")
                    status, payload = api.handle(method, req_path, query=query, body=body)
                    if isinstance(payload, ExportPayload):
                        encoded = quote(payload.filename, safe="")
                        fallback = payload.filename.encode("ascii", "replace").decode("ascii")
                        self._send_bytes(
                            status, payload.data, payload.media_type,
                            disposition=f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{encoded}',
                        )
                    else:
                        self._send_json(status, payload)
                    return

                if method in ("GET", "HEAD"):
                    self._serve_static(req_path)
                    return

                self._send_json(
                    405,
                    {"error": {"code": "INVALID_INPUT", "message": "不支持的请求方法", "field": None}},
                )

            def do_GET(self) -> None:  # noqa: N802
                self._handle_any("GET")

            def do_HEAD(self) -> None:  # noqa: N802
                self._handle_any("HEAD")

            def do_POST(self) -> None:  # noqa: N802
                self._handle_any("POST")

            def do_PUT(self) -> None:  # noqa: N802
                self._handle_any("PUT")

            def do_DELETE(self) -> None:  # noqa: N802
                self._handle_any("DELETE")

        return Handler

    def start(self) -> str:
        """在后台守护线程启动本地 HTTP 服务，返回完整访问地址。"""
        if self._httpd is not None:
            return self.url

        handler_cls = self._build_handler_cls()
        self._httpd = ThreadingHTTPServer((self._host, self._requested_port), handler_cls)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="fitpulse-web-server",
            daemon=True,
        )
        self._thread.start()
        return self.url

    def serve_forever(self) -> None:
        """阻塞运行本地 HTTP 服务（供 `python -m fitpulse --web` 独立模式使用）。"""
        if self._httpd is None:
            handler_cls = self._build_handler_cls()
            self._httpd = ThreadingHTTPServer((self._host, self._requested_port), handler_cls)
            self._httpd.daemon_threads = True
        try:
            self._httpd.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self) -> None:
        """安全停止服务并释放端口。"""
        httpd = self._httpd
        if httpd is None:
            return
        self._httpd = None
        try:
            httpd.shutdown()
        except Exception:
            pass
        try:
            httpd.server_close()
        except Exception:
            pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
