"""独立运行 FitPulse 本地 Web 预览服务：`python -m fitpulse.web --port 8765`。"""

from __future__ import annotations

import argparse
import time

from fitpulse.accounts import AccountManager

from .server import FitPulseWebServer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动 FitPulse 本地 Web 服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    args = parser.parse_args(argv)

    manager = AccountManager()
    server = FitPulseWebServer(manager, host=args.host, port=args.port)
    url = server.start()
    print(f"FitPulse 本地服务已启动：{url}", flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n正在关闭 FitPulse 本地服务...", flush=True)
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
