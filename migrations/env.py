from alembic import context

from backend.app import models
from backend.app.core.db import engine

with engine.connect() as connection:
    context.configure(
        connection=connection, target_metadata=models.SQLModel.metadata
    )
    with context.begin_transaction():
        context.run_migrations()
