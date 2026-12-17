import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parent / "india5.db"

NEW_COLUMNS = {
    "event_date": "DATE",
    "event_time": "TIME",
    "event_timezone": "VARCHAR(64)",
    "event_date_evidence": "TEXT",
    "event_time_evidence": "TEXT",
}


def migrate():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    connection = sqlite3.connect(DATABASE_PATH)

    try:
        cursor = connection.cursor()

        cursor.execute("PRAGMA table_info(news_articles)")
        existing_columns = {
            row[1] for row in cursor.fetchall()
        }

        if not existing_columns:
            raise RuntimeError(
                "news_articles table was not found."
            )

        added_columns = []

        for column_name, column_type in NEW_COLUMNS.items():

            if column_name in existing_columns:
                print(f"Already exists: {column_name}")
                continue

            sql = (
                f"ALTER TABLE news_articles "
                f"ADD COLUMN {column_name} {column_type}"
            )

            cursor.execute(sql)
            added_columns.append(column_name)

            print(f"Added: {column_name}")

        connection.commit()

        print("\nMigration completed successfully.")
        print(f"Database: {DATABASE_PATH}")
        print(f"New columns added: {len(added_columns)}")

        cursor.execute("PRAGMA table_info(news_articles)")

        print("\nCurrent event date/time columns:")

        for row in cursor.fetchall():
            if row[1] in NEW_COLUMNS or row[1] == "event_at":
                print(f"{row[1]} ({row[2]})")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()