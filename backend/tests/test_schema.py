"""db-setup.sql is the production schema. It must match the models the code uses."""

from pathlib import Path

from app.cli import schema_sql

DB_SETUP = Path(__file__).resolve().parents[2] / "db-setup.sql"


def test_db_setup_sql_matches_the_models() -> None:
    current = DB_SETUP.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert current == schema_sql(), (
        "db-setup.sql is out of date. Regenerate it from backend/: "
        "python -m app.cli schema-sql > ../db-setup.sql"
    )
