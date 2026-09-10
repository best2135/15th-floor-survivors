import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://workspace:"
    "local-development-only@localhost:54329/workspace_test",
)
os.environ["SETUP_KEY"] = "test-setup-key-with-at-least-32-characters"
os.environ["PROVIDER_ENCRYPTION_KEY"] = (
    "test-provider-key-with-at-least-32-characters"
)
os.environ["SECURE_COOKIES"] = "false"

import pytest
from sqlalchemy import text

from backend.app.core.db import engine


@pytest.fixture(autouse=True)
def clean_database():
    assert engine.url.database and engine.url.database.endswith("_test")
    with engine.begin() as connection:
        tables = connection.execute(
            text(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                "AND tablename != 'alembic_version'"
            )
        )
        for (table,) in tables:
            connection.execute(text(f'TRUNCATE TABLE "{table}" CASCADE'))
