# FitPulse · 基于Python的个人健身与健康管理系统

当前阶段：**已完成全部核心功能（任务 1–7）开发与 T1–T7 验收测试**，可直接本地离线运行。

| 开工时要解决的问题 | 入口 |
| --- | --- |
| 谁负责什么，先做哪一步？ | [分工和开发顺序](PRODUCT.md) |
| 界面如何调用业务代码，失败如何处理？ | [Python接口 v1](docs/API.md) |
| 数据放在哪里，怎样避免重复？ | [数据设计](docs/DATABASE.md) · [建表脚本](db/schema.sql) |
| 图表怎么算，如何证明结果正确？ | [统计与验收用例](docs/ACCEPTANCE.md) |
| 分支怎么建，提交怎么写，冲突怎么办？ | [Git协作规范](CONTRIBUTING.md) · [合并申请模板](.github/pull_request_template.md) |

## 技术方案（建议）

面向单人、单机、离线使用。建议用Python 3.12和PySide6做桌面窗口，用Matplotlib嵌入图表，用标准库sqlite3读写本地文件。界面直接调用Python服务，组员可用固定返回值先做页面。以后如需联网，可在服务外增加网络接口。

## 现在可以运行的检查

在仓库根目录用PowerShell执行。只使用Python标准库，临时数据库随进程退出释放。

```powershell
python --version
python -c "import sqlite3,pathlib; c=sqlite3.connect(':memory:'); c.executescript(pathlib.Path('db/schema.sql').read_text(encoding='utf-8')); print(c.execute('PRAGMA integrity_check').fetchone())"
```

预期输出包含 `('ok',)`。

## 已验证运行环境与启动命令

- **Python**：`3.12.5`（内置 `sqlite3 3.45.3`，支持 `STRICT` 表）
- **第三方依赖**（见 [requirements.txt](requirements.txt)）：`PySide6 6.12.1`、`matplotlib 3.11.2`、`pytest 9.2.0`

首次安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

启动桌面应用（自动在 `data/fitpulse.db` 创建本地数据库）：

```powershell
.\.venv\Scripts\python.exe -m fitpulse
```

运行全部自动化测试（含 T1–T7 验收用例）：

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
