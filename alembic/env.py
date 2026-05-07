"""
Alembic env.py — Africa Platform.
Charge les modèles SQLAlchemy et active TimescaleDB.

Fix Windows : psycopg2 crash avec UnicodeDecodeError quand le CWD
contient des caractères non-ASCII (ex: 'Développement').
Solution : connexion via paramètres explicites au lieu d'une DSN string.
"""
import os
import sys
from logging.config import fileConfig
from urllib.parse import urlparse

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, pool

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
load_dotenv()

from src.models import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_engine():
    url_str = os.getenv(
        "DATABASE_URL",
        config.get_main_option("sqlalchemy.url")
        or "postgresql://postgres:monmotdepasse@localhost:5433/africa_db",
    )
    parsed = urlparse(url_str)

    import psycopg2

    def connect():
        return psycopg2.connect(
            host=parsed.hostname or "localhost",
            port=parsed.port or 5433,
            dbname=parsed.path.lstrip("/"),
            user=parsed.username or "postgres",
            password=parsed.password or "monmotdepasse",
            client_encoding="utf8",
        )

    return create_engine(
        "postgresql+psycopg2://",
        creator=connect,
        poolclass=pool.NullPool,
    )


def run_migrations_offline():
    url = os.getenv("DATABASE_URL")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = get_engine()

    with connectable.connect() as connection:
        try:
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
            connection.commit()
        except Exception:
            connection.rollback()

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()