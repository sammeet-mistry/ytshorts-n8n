
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, select, update, text

# Load the backend's PostgreSQL configuration.
BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / ".env", override=True)

DATABASE_URL = os.getenv("DATABASE_URL", "")

if not DATABASE_URL.startswith("postgresql+psycopg://"):
    raise RuntimeError(
        "DATABASE_URL must point to PostgreSQL using "
        "postgresql+psycopg://"
    )

# Import models so SQLAlchemy knows all four tables.
from app.database import Base
from app.news.models import (
    NewsArticle,
    Episode,
    EpisodeStory,
    StoryScript,
)

SOURCE_DB = BACKEND_DIR / "india5.db"

if not SOURCE_DB.exists():
    raise FileNotFoundError(f"SQLite database not found: {SOURCE_DB}")

source_engine = create_engine(f"sqlite:///{SOURCE_DB.as_posix()}")
target_engine = create_engine(DATABASE_URL)

TABLES = [
    NewsArticle,
    Episode,
    EpisodeStory,
    StoryScript,
]


def migrate():
    print("Checking source database...")

    with source_engine.connect() as source:
        violations = source.exec_driver_sql(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise RuntimeError(
                f"SQLite foreign-key violations found: {violations}"
            )

        source_counts = {}

        for model in TABLES:
            table = model.__table__
            count = source.exec_driver_sql(
                f'SELECT COUNT(*) FROM "{table.name}"'
            ).scalar_one()

            source_counts[table.name] = count
            print(f"SQLite {table.name}: {count} rows")

    print("\nChecking PostgreSQL destination...")

    inspector = inspect(target_engine)

    if inspector.get_table_names():
        raise RuntimeError(
            "PostgreSQL is not empty. Migration stopped to prevent "
            "overwriting existing data."
        )

    print("PostgreSQL is empty. Creating tables...")

    Base.metadata.create_all(bind=target_engine)

    print("Starting transactional migration...")

    with target_engine.begin() as destination:
        # Copy parent tables before dependent tables.
        for model in TABLES:
            table = model.__table__

            with source_engine.connect() as source:
                rows = source.execute(
                    select(table)
                ).mappings().all()

            records = [dict(row) for row in rows]

            # Avoid self-referencing foreign-key ordering problems.
            if table.name == "news_articles":
                for record in records:
                    record["duplicate_of_id"] = None

            if records:
                destination.execute(table.insert(), records)

            print(f"Copied {len(records)} rows into {table.name}")

        # Restore self-referencing article relationships.
        article_table = NewsArticle.__table__

        with source_engine.connect() as source:
            references = source.execute(
                select(
                    article_table.c.id,
                    article_table.c.duplicate_of_id,
                ).where(article_table.c.duplicate_of_id.is_not(None))
            ).all()

        for article_id, duplicate_id in references:
            destination.execute(
                update(article_table)
                .where(article_table.c.id == article_id)
                .values(duplicate_of_id=duplicate_id)
            )

        # Reset PostgreSQL sequences to the highest imported IDs.
        for model in TABLES:
            table = model.__table__

            if "id" not in table.c:
                continue

            max_id = destination.execute(
                select(table.c.id).order_by(table.c.id.desc()).limit(1)
            ).scalar_one_or_none()

            if max_id is not None:
                destination.execute(
                    text(
                        "SELECT setval("
                        "pg_get_serial_sequence(:table_name, 'id'), "
                        ":max_id, true)"
                    ),
                    {
                        "table_name": table.name,
                        "max_id": max_id,
                    },
                )

        # Verify counts inside the transaction.
        for model in TABLES:
            table = model.__table__

            actual = destination.execute(
                select(text("COUNT(*)")).select_from(table)
            ).scalar_one()

            expected = source_counts[table.name]

            if actual != expected:
                raise RuntimeError(
                    f"Count mismatch in {table.name}: "
                    f"expected {expected}, got {actual}"
                )

            print(f"Verified {table.name}: {actual} rows")

    print("\nMIGRATION COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    try:
        migrate()
    finally:
        source_engine.dispose()
        target_engine.dispose()
