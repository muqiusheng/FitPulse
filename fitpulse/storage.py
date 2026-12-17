import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Self

from .models import STORAGE_ERROR, FitPulseError

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
SCHEMA_PATH: Path = PROJECT_ROOT / 'db' / 'schema.sql'
_INIT_ERROR = '数据库初始化失败，请检查存储位置后重试'


def default_db_path() -> Path:
    return PROJECT_ROOT / 'data' / 'fitpulse.db'


class Database:
    def __init__(
        self, db_path: str | Path | None = None, *, schema_path: Path | None = None
    ) -> None:
        if sqlite3.sqlite_version_info < (3, 37, 0):
            raise FitPulseError(STORAGE_ERROR, '数据库需要 SQLite 3.37 或更高版本')

        self._schema_path = schema_path if schema_path is not None else SCHEMA_PATH
        self._path: Path | str = ':memory:'
        try:
            if str(db_path) != ':memory:':
                self._path = default_db_path() if db_path is None else Path(db_path)
                self._path.parent.mkdir(parents=True, exist_ok=True)
            self._connection = sqlite3.connect(self._path, isolation_level=None)
        except (OSError, sqlite3.Error) as exc:
            raise FitPulseError(STORAGE_ERROR, _INIT_ERROR) from exc

        self._connection.row_factory = sqlite3.Row
        try:
            self.initialize()
        except FitPulseError:
            self.close()
            raise

    @property
    def path(self) -> Path | str:
        return self._path

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    def initialize(self) -> None:
        try:
            if self.connection.in_transaction:
                raise FitPulseError(STORAGE_ERROR, '事务中不能重新初始化数据库')
            script = self._schema_path.read_text(encoding='utf-8')
            with self.connection:
                self.connection.executescript(script)
        except (OSError, UnicodeError, sqlite3.Error) as exc:
            raise FitPulseError(STORAGE_ERROR, _INIT_ERROR) from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        '''显式开启事务，由连接上下文在退出时提交或回滚。'''
        try:
            if self.connection.in_transaction:
                raise FitPulseError(STORAGE_ERROR, '不支持嵌套事务')
            with self.connection:
                self.connection.execute('BEGIN')
                yield self.connection
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, '数据库操作失败，请检查存储位置后重试') from exc

    def integrity_check(self) -> bool:
        try:
            return self.connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, '数据库完整性检查失败') from exc

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
