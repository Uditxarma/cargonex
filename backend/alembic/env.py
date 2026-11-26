from logging.config import fileConfig

from alembic import context

import app.models  # noqa: F401
from app.db import Base, engine

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)

# ponytail: online mode only; add offline (--sql) if a DBA wants to review prod migrations as SQL
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
