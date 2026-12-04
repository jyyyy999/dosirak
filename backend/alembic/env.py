"""Alembic 환경. 대상 메타데이터는 app.models, URL은 설정(DATABASE_URL).

테스트처럼 URL을 바꾸려면 config.attributes["connection"]에 Connection을 넣거나
sqlalchemy.url 옵션을 설정한다.
"""

from logging.config import fileConfig

from sqlalchemy import Connection, engine_from_config, pool

from alembic import context
from app import models  # noqa: F401 - 모델을 메타데이터에 등록
from app.config import get_settings
from app.db import Base
from app.records import threshold_claims  # noqa: F401 - 기간별 발송 키

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    return config.get_main_option("sqlalchemy.url") or get_settings().database_url


def _configure(connection: Connection | None = None) -> None:
    kwargs = {
        "target_metadata": target_metadata,
        "render_as_batch": True,  # SQLite ALTER 제약 대응
        "compare_type": True,
    }
    if connection is None:
        context.configure(url=_url(), literal_binds=True, **kwargs)
    else:
        context.configure(connection=connection, **kwargs)


def run_migrations_offline() -> None:
    _configure()
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()
        return

    connectable = engine_from_config(
        {"sqlalchemy.url": _url()}, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with connectable.connect() as conn:
        _configure(conn)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
