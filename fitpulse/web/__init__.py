"""FitPulse 本地 Web API 与静态界面服务包。

使用 Python 标准库提供线程安全的本地 REST API 与前端静态资源托管，
供 PySide6 QWebEngineView 桌面壳与本地浏览器共用，零新增第三方依赖。
"""

from .api import FitPulseApiApp
from .server import FitPulseWebServer

__all__ = ["FitPulseApiApp", "FitPulseWebServer"]
