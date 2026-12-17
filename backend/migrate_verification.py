
from sqlalchemy import inspect, text

from app.database import engine


NEW_COLUMNS = {
    "event_fingerprint": "VARCHAR(64)",
    "duplicate_of_id": "INTEGER REFERENCES news_articles(id)",
    "event_match_score": "FLOAT",
    "corroborating_sources": "TEXT",
    "corroborating_source_count": "INTEGER",
    "verification_notes": "TEXT",
    "verification_checked_at": "DATETIME"
}


def migrate_database():

    inspector = inspect(engine)

    if "news_articles" not in inspector.get_table_names():
        raise RuntimeError(
            "news_articles table does not exist."
        )

    existing_columns = {
        column["name"]
        for column in inspector.get_columns("news_articles")
    }

    with engine.begin() as connection:

        for column_name, column_type in NEW_COLUMNS.items():

            if column_name not in existing_columns:

                connection.execute(
                    text(
                        f"ALTER TABLE news_articles "
                        f"ADD COLUMN {column_name} {column_type}"
                    )
                )

                print(f"Added column: {column_name}")

            else:
                print(f"Already exists: {column_name}")

    print("\nVerification migration completed successfully.")


if __name__ == "__main__":
    migrate_database()
