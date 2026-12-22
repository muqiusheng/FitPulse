"""FitPulse 本地多账号管理：每个账号对应独立 SQLite 数据库文件。

设计原则：
- 不改动现有单库 schema.sql 与 v1 服务接口，保证全部 220 项既有测试零回归；
- 账号注册表保存在 `data/accounts.json`，各账号数据存放在 `data/accounts/<id>.db`；
- 首次初始化自动灌入 5 组典型测试账号（4 组不同健康场景 + 1 组空白账号），
  并支持新建自定义空白账号、删除自定义账号与一键重置测试数据。
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from .demo_data import PRESET_ACCOUNT_IDS, PRESET_ACCOUNTS, seed_preset_account
from .models import INVALID_INPUT, NOT_FOUND, STORAGE_ERROR, FitPulseError
from .storage import PROJECT_ROOT, Database

_CUSTOM_AVATAR_STYLES: tuple[tuple[str, str, str], ...] = (
    ("#0B8C75", "#E6F7F3", "success"),
    ("#1D4ED8", "#EFF6FF", "info"),
    ("#6D28D9", "#F5F3FF", "violet"),
    ("#B45309", "#FFFBEB", "warning"),
)


@dataclass(frozen=True)
class AccountInfo:
    """单个本地测试/使用账号的展示与存储元信息。"""

    id: str
    name: str
    tag: str
    subtitle: str
    avatar_fg: str
    avatar_bg: str
    badge_tone: str
    db_filename: str
    is_demo: bool = True

    @property
    def avatar_char(self) -> str:
        text = self.name.strip()
        return text[0] if text else "账"


def default_data_dir() -> Path:
    return PROJECT_ROOT / "data"


def _remove_db_files(path: Path) -> None:
    """清理 SQLite 主库及可能存在的 WAL/SHM/Journal 附属文件。"""
    for candidate in (
        path,
        Path(f"{path}-wal"),
        Path(f"{path}-shm"),
        Path(f"{path}-journal"),
    ):
        try:
            if candidate.exists():
                candidate.unlink()
        except OSError as exc:
            raise FitPulseError(
                STORAGE_ERROR,
                f"无法清理旧账号数据文件：{candidate.name}",
            ) from exc


class AccountManager:
    """管理本地多账号列表、当前激活账号与各账号独立 SQLite 数据库。"""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        self._data_dir = default_data_dir() if data_dir is None else Path(data_dir)
        self._accounts_dir = self._data_dir / "accounts"
        self._registry_path = self._data_dir / "accounts.json"
        self._today_fn = today_fn
        self._accounts: list[AccountInfo] = []
        self._active_id: str = ""
        self._ensure_initialized()

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def accounts_dir(self) -> Path:
        return self._accounts_dir

    @property
    def registry_path(self) -> Path:
        return self._registry_path

    # ------------------------------------------------------------------
    # 初始化与持久化
    # ------------------------------------------------------------------
    def _ensure_initialized(self) -> None:
        try:
            self._accounts_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise FitPulseError(STORAGE_ERROR, "无法创建本地账号存储目录") from exc

        if self._registry_path.is_file():
            self._load_registry()
            self._ensure_missing_demo_dbs()
            return

        # 首次启动：创建全部内置测试账号并写入示例数据
        self._accounts = []
        for spec in PRESET_ACCOUNTS:
            info = AccountInfo(
                id=spec.id,
                name=spec.name,
                tag=spec.tag,
                subtitle=spec.subtitle,
                avatar_fg=spec.avatar_fg,
                avatar_bg=spec.avatar_bg,
                badge_tone=spec.badge_tone,
                db_filename=f"{spec.id}.db",
                is_demo=True,
            )
            self._accounts.append(info)
            db_file = self._accounts_dir / info.db_filename
            if not db_file.exists():
                self._seed_demo_file(info.id, db_file)

        self._active_id = self._accounts[0].id
        self._save_registry()

    def _seed_demo_file(self, account_id: str, db_file: Path) -> None:
        _remove_db_files(db_file)
        with Database(db_file) as db:
            seed_preset_account(account_id, db, today_fn=self._today_fn)

    def _ensure_missing_demo_dbs(self) -> None:
        for acc in self._accounts:
            db_file = self._accounts_dir / acc.db_filename
            if not db_file.exists():
                if acc.is_demo and acc.id in PRESET_ACCOUNT_IDS:
                    self._seed_demo_file(acc.id, db_file)
                else:
                    with Database(db_file):
                        pass

    def _load_registry(self) -> None:
        try:
            raw = json.loads(self._registry_path.read_text(encoding="utf-8"))
            items = [AccountInfo(**entry) for entry in raw.get("accounts", [])]
            if not items:
                raise ValueError("accounts list is empty")
            active_id = str(raw.get("active_id", ""))
            valid_ids = {item.id for item in items}
            self._accounts = items
            self._active_id = active_id if active_id in valid_ids else items[0].id
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise FitPulseError(STORAGE_ERROR, "读取本地账号配置失败，请检查数据目录") from exc

    def _save_registry(self) -> None:
        payload = {
            "version": 1,
            "active_id": self._active_id,
            "accounts": [asdict(acc) for acc in self._accounts],
        }
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            tmp_path = self._registry_path.with_suffix(".json.tmp")
            tmp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp_path.replace(self._registry_path)
        except OSError as exc:
            raise FitPulseError(STORAGE_ERROR, "保存本地账号配置失败，请检查磁盘权限") from exc

    # ------------------------------------------------------------------
    # 查询与切换
    # ------------------------------------------------------------------
    def list_accounts(self) -> list[AccountInfo]:
        return list(self._accounts)

    def get_account(self, account_id: str) -> AccountInfo:
        for acc in self._accounts:
            if acc.id == account_id:
                return acc
        raise FitPulseError(NOT_FOUND, f"未找到指定账号：{account_id}")

    def active_account(self) -> AccountInfo:
        return self.get_account(self._active_id)

    def db_path(self, account_id: str | None = None) -> Path:
        acc = self.active_account() if account_id is None else self.get_account(account_id)
        return self._accounts_dir / acc.db_filename

    def open_database(self, account_id: str | None = None) -> Database:
        return Database(self.db_path(account_id))

    def switch_account(self, account_id: str) -> tuple[AccountInfo, Database]:
        """切换当前激活账号、持久化选择并打开对应独立数据库。"""
        acc = self.get_account(account_id)
        db = Database(self._accounts_dir / acc.db_filename)
        self._active_id = acc.id
        try:
            self._save_registry()
        except FitPulseError:
            db.close()
            raise
        return acc, db

    # ------------------------------------------------------------------
    # 创建、删除与重置测试数据
    # ------------------------------------------------------------------
    def create_account(
        self,
        name: str,
        *,
        tag: str = "自定义账号",
        subtitle: str = "新建本地空白测试账号",
    ) -> AccountInfo:
        cleaned = name.strip()
        if not cleaned:
            raise FitPulseError(INVALID_INPUT, "请填写账号名称", field="name")
        if len(cleaned) > 20:
            raise FitPulseError(INVALID_INPUT, "账号名称请控制在 20 个字以内", field="name")
        if any(acc.name == cleaned for acc in self._accounts):
            raise FitPulseError(INVALID_INPUT, f"已存在名为“{cleaned}”的账号", field="name")

        slug = re.sub(r"[^a-z0-9]+", "_", cleaned.lower()).strip("_")
        suffix = uuid.uuid4().hex[:6]
        account_id = f"user_{slug}_{suffix}" if slug else f"user_{suffix}"
        fg, bg, tone = _CUSTOM_AVATAR_STYLES[len(self._accounts) % len(_CUSTOM_AVATAR_STYLES)]

        info = AccountInfo(
            id=account_id,
            name=cleaned,
            tag=tag.strip() or "自定义账号",
            subtitle=subtitle.strip() or "新建本地空白测试账号",
            avatar_fg=fg,
            avatar_bg=bg,
            badge_tone=tone,
            db_filename=f"{account_id}.db",
            is_demo=False,
        )
        db_file = self._accounts_dir / info.db_filename
        with Database(db_file):
            pass

        self._accounts.append(info)
        self._save_registry()
        return info

    def delete_account(self, account_id: str) -> AccountInfo:
        """删除自定义账号及其独立数据库文件，返回删除后的激活账号。"""
        acc = self.get_account(account_id)
        if acc.is_demo:
            raise FitPulseError(INVALID_INPUT, "内置示例测试账号不可删除，可选择“重置测试数据”恢复初始状态")
        if len(self._accounts) <= 1:
            raise FitPulseError(INVALID_INPUT, "至少需要保留一个可用账号")

        _remove_db_files(self._accounts_dir / acc.db_filename)
        self._accounts = [item for item in self._accounts if item.id != account_id]
        if self._active_id == account_id:
            self._active_id = self._accounts[0].id
        self._save_registry()
        return self.active_account()

    def reset_demo_account(self, account_id: str) -> AccountInfo:
        """重建单个内置测试账号的数据库。调用前请先关闭指向该文件的 Database 连接。"""
        acc = self.get_account(account_id)
        if not acc.is_demo or acc.id not in PRESET_ACCOUNT_IDS:
            raise FitPulseError(INVALID_INPUT, "仅内置示例账号支持一键重置")
        self._seed_demo_file(acc.id, self._accounts_dir / acc.db_filename)
        return acc

    def reset_all_demo_accounts(self) -> None:
        """将全部内置测试账号恢复为初始示例数据（保留自定义账号）。

        注意：调用方在 Windows 上应先关闭当前打开的 Database 连接，再执行重置。
        """
        custom_accounts = [acc for acc in self._accounts if not acc.is_demo]
        rebuilt_demos: list[AccountInfo] = []
        for spec in PRESET_ACCOUNTS:
            info = AccountInfo(
                id=spec.id,
                name=spec.name,
                tag=spec.tag,
                subtitle=spec.subtitle,
                avatar_fg=spec.avatar_fg,
                avatar_bg=spec.avatar_bg,
                badge_tone=spec.badge_tone,
                db_filename=f"{spec.id}.db",
                is_demo=True,
            )
            self._seed_demo_file(info.id, self._accounts_dir / info.db_filename)
            rebuilt_demos.append(info)

        self._accounts = rebuilt_demos + custom_accounts
        valid_ids = {acc.id for acc in self._accounts}
        if self._active_id not in valid_ids:
            self._active_id = self._accounts[0].id
        self._save_registry()
