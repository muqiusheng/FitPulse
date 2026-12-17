# FitPulse · 基于Python的个人健身与健康管理系统

当前阶段为开发准备。仓库提供设计文档、可执行建表脚本和协作模板，应用入口及业务功能待开发。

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

预期输出包含 `('ok',)`。进入界面开发阶段后，在项目虚拟环境中安装PySide6和Matplotlib，由首位完成窗口验证的组员记录可用版本及启动命令。
