"""PostgreSQL-адаптер: чтение таблиц из БД через SQLAlchemy/psycopg.

Поддерживает:
- Чтение всех известных таблиц (KNOWN_TABLES) по именам
- Параметры подключения через env/конфиг/флаги CLI
- Чанковое чтение для больших таблиц (chunksize)
- Безопасность: URL.create, quoting identifiers, no public execute()
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Iterator

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import URL

from ..core import KNOWN_TABLES, DataLoadError

_SCHEMA_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")
_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")


def _validate_schema(schema: str) -> str:
    """Валидировать имя схемы PostgreSQL: только буквы, цифры, подчёркивание."""
    if not schema or not _SCHEMA_RE.match(schema):
        raise ValueError(
            f"Недопустимое имя схемы PostgreSQL: {schema!r}. "
            "Разрешены только буквы, цифры и подчёркивание."
        )
    return schema


def _quote_ident(ident: str) -> str:
    """Квотировать идентификатор PostgreSQL (схему, таблицу, колонку)."""
    if not _IDENT_RE.match(ident):
        raise ValueError(f"Недопустимый идентификатор: {ident!r}")
    return f'"{ident}"'


@dataclass
class PostgresConfig:
    """Конфигурация подключения к PostgreSQL."""

    host: str = "localhost"
    port: int = 5432
    database: str = ""
    user: str = ""
    password: str = field(default="", repr=False)
    schema: str = "public"
    chunksize: int | None = None

    def __post_init__(self):
        if self.schema:
            _validate_schema(self.schema)

    @property
    def url(self) -> URL:
        """SQLAlchemy URL object (безопасное построение DSN)."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
        )

    @property
    def dsn(self) -> str:
        """DSN для SQLAlchemy (URL-экранированный, обратная совместимость)."""
        return self.url.render_as_string(hide_password=False)

    @property
    def async_url(self) -> URL:
        """URL для asyncpg."""
        return URL.create(
            drivername="postgresql",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
        )

    @property
    def async_dsn(self) -> str:
        """DSN для asyncpg (URL-экранированный, обратная совместимость)."""
        return self.async_url.render_as_string(hide_password=False)


def _config_from_env() -> PostgresConfig:
    """Собрать конфиг из переменных окружения."""
    return PostgresConfig(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", ""),
        user=os.getenv("PGUSER", ""),
        password=os.getenv("PGPASSWORD", ""),
        schema=os.getenv("PGSCHEMA", "public"),
        chunksize=int(os.getenv("PGCHUNKSIZE", "0")) or None,
    )


def _config_from_dict(data: dict) -> PostgresConfig:
    """Собрать конфиг из словаря (YAML-конфиг)."""
    return PostgresConfig(
        host=data.get("host", "localhost"),
        port=data.get("port", 5432),
        database=data.get("database", ""),
        user=data.get("user", ""),
        password=data.get("password", ""),
        schema=data.get("schema", "public"),
        chunksize=data.get("chunksize"),
    )


def create_engine_from_config(config: PostgresConfig) -> Engine:
    """Создать синхронный SQLAlchemy engine."""
    return create_engine(config.url, pool_pre_ping=True)


def load_tables_postgres(
    config: PostgresConfig,
    skip_patterns: tuple[str, ...] = (),
) -> dict[str, pd.DataFrame]:
    """Прочитать все известные таблицы из PostgreSQL.

    Возвращает словарь таблиц, как load_tables из core.py.
    Excel-таблицы (macro_survey) в БД не хранятся — их нужно подавать файлами.
    """
    engine = create_engine_from_config(config)
    tables: dict[str, pd.DataFrame] = {}
    errors: list[str] = []

    try:
      with engine.connect() as conn:
        # Проверяем схему (валидирована regex — только безопасные символы)
        schema = _validate_schema(config.schema)
        conn.execute(text(f'SET search_path TO {_quote_ident(schema)}'))

        # Получаем список таблиц в схеме
        result = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_type = 'BASE TABLE'"
            ),
            {"schema": config.schema},
        )
        existing_tables = {row[0].lower() for row in result}

        # Читаем известные таблицы
        for table_name in sorted(KNOWN_TABLES):
            if any(table_name == p or table_name.startswith(p) for p in skip_patterns):
                continue
            if table_name not in existing_tables:
                continue
            q_table = _quote_ident(table_name)
            try:
                if config.chunksize:
                    # Чанковое чтение — конкатенируем
                    chunks = list(pd.read_sql(
                        f'SELECT * FROM {q_table}',
                        conn,
                        chunksize=config.chunksize,
                    ))
                    df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
                else:
                    df = pd.read_sql(f'SELECT * FROM {q_table}', conn)
                tables[table_name] = df
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{table_name}: {type(exc).__name__}: {exc}")
    finally:
        engine.dispose()

    if errors:
        raise DataLoadError(errors, tables)
    return tables


def load_tables_postgres_streaming(
    config: PostgresConfig,
    skip_patterns: tuple[str, ...] = (),
) -> Iterator[dict[str, pd.DataFrame]]:
    """Итеративное чтение таблиц из PostgreSQL чанками.

    Возвращает генератор, выдающий словарь таблиц для каждого чанка.
    Excel-таблицы не поддерживаются (в БД не хранятся).
    """
    if not config.chunksize:
        raise ValueError("chunksize должен быть задан для streaming-режима")

    engine = create_engine_from_config(config)

    try:
      with engine.connect() as conn:
        schema = _validate_schema(config.schema)
        conn.execute(text(f'SET search_path TO {_quote_ident(schema)}'))

        # Проверяем существующие таблицы
        result = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_type = 'BASE TABLE'"
            ),
            {"schema": config.schema},
        )
        existing_tables = {row[0].lower() for row in result}

        # Создаем итераторы для каждой таблицы
        readers: dict[str, Iterator[pd.DataFrame]] = {}
        for table_name in sorted(KNOWN_TABLES):
            if any(table_name.startswith(p) for p in skip_patterns):
                continue
            if table_name not in existing_tables:
                continue
            q_table = _quote_ident(table_name)
            try:
                readers[table_name] = pd.read_sql(
                    f'SELECT * FROM {q_table}',
                    conn,
                    chunksize=config.chunksize,
                )
            except Exception as exc:  # noqa: BLE001
                raise DataLoadError([f"{table_name}: {type(exc).__name__}: {exc}"], {})

        # Итеративно выдаем чанки
        active_readers = set(readers.keys())
        while active_readers:
            chunk_tables: dict[str, pd.DataFrame] = {}
            to_remove = set()
            for name in active_readers:
                try:
                    chunk = next(readers[name])
                    chunk_tables[name] = chunk
                except StopIteration:
                    to_remove.add(name)
            active_readers -= to_remove
            if chunk_tables:
                yield chunk_tables
    finally:
        engine.dispose()


def get_postgres_config(
    cli_args: dict | None = None,
    yaml_config: dict | None = None,
) -> PostgresConfig:
    """Объединить конфиг из приоритетов: CLI > YAML > ENV > defaults.

    Порядок приоритета (позднее перезаписывает более раннее):
    1. defaults
    2. ENV (PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD, PGSCHEMA, PGCHUNKSIZE)
    3. YAML config (postgres section)
    4. CLI args (--pg-host, --pg-port, --pg-database, --pg-user, --pg-password, --pg-schema, --pg-chunksize)
    """
    config = PostgresConfig()

    # 1. ENV
    env_config = _config_from_env()
    if env_config.host != "localhost":
        config.host = env_config.host
    if env_config.port != 5432:
        config.port = env_config.port
    if env_config.database:
        config.database = env_config.database
    if env_config.user:
        config.user = env_config.user
    if env_config.password:
        config.password = env_config.password
    if env_config.schema != "public":
        config.schema = env_config.schema
    if env_config.chunksize:
        config.chunksize = env_config.chunksize

    # 2. YAML (перезаписываем любые явно указанные ключи, включая дефолты localhost/5432/public)
    if yaml_config and isinstance(yaml_config.get("postgres"), dict):
        pg_dict = yaml_config["postgres"]
        if "host" in pg_dict and pg_dict["host"] is not None:
            config.host = str(pg_dict["host"])
        if "port" in pg_dict and pg_dict["port"] is not None:
            config.port = int(pg_dict["port"])
        if "database" in pg_dict and pg_dict["database"] is not None:
            config.database = str(pg_dict["database"])
        if "user" in pg_dict and pg_dict["user"] is not None:
            config.user = str(pg_dict["user"])
        if "password" in pg_dict and pg_dict["password"] is not None:
            config.password = str(pg_dict["password"])
        if "schema" in pg_dict and pg_dict["schema"] is not None:
            config.schema = _validate_schema(str(pg_dict["schema"]))
        if "chunksize" in pg_dict and pg_dict["chunksize"] is not None:
            config.chunksize = int(pg_dict["chunksize"])

    # 3. CLI
    if cli_args:
        if cli_args.get("pg_host"):
            config.host = cli_args["pg_host"]
        if cli_args.get("pg_port"):
            config.port = cli_args["pg_port"]
        if cli_args.get("pg_database"):
            config.database = cli_args["pg_database"]
        if cli_args.get("pg_user"):
            config.user = cli_args["pg_user"]
        if cli_args.get("pg_password"):
            config.password = cli_args["pg_password"]
        if cli_args.get("pg_schema"):
            config.schema = cli_args["pg_schema"]
        if cli_args.get("pg_chunksize"):
            config.chunksize = cli_args["pg_chunksize"]

    return config
