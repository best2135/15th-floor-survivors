import os
import subprocess
import sys

from sqlalchemy import create_engine, text

url = os.environ.get(
    "BROWSER_DATABASE_URL",
    "postgresql+psycopg://workspace:"
    "local-development-only@localhost:54329/workspace_browser_test",
)
engine = create_engine(url)
if not engine.url.database or not engine.url.database.endswith(
    "_browser_test"
):
    raise RuntimeError(
        "Browser checks require a dedicated _browser_test database."
    )
with engine.begin() as connection:
    connection.execute(text("DROP SCHEMA public CASCADE"))
    connection.execute(text("CREATE SCHEMA public"))
engine.dispose()
os.environ.update(
    DATABASE_URL=url,
    SETUP_KEY="browser-test-setup-key-with-32-characters",
    PROVIDER_ENCRYPTION_KEY="browser-provider-key-with-32-characters",
    SECURE_COOKIES="false",
    ALLOWED_ORIGINS='["http://localhost:5174"]',
)
subprocess.run(["uv", "run", "alembic", "upgrade", "head"], check=True)
os.execv(
    sys.executable,
    [
        sys.executable,
        "-m",
        "uvicorn",
        "tests.browser_app:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8001",
    ],
)
