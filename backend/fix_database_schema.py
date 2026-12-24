import sqlite3
import shutil
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).resolve().parent / "india5.db"

if not DB_PATH.exists():
    raise FileNotFoundError(f"Database not found: {DB_PATH}")

# Create a timestamped backup before modifying anything.
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_PATH = DB_PATH.with_name(
    f"india5_before_schema_fix_{timestamp}.db"
)

shutil.copy2(DB_PATH, BACKUP_PATH)
print(f"Backup created: {BACKUP_PATH}")

MISSING_COLUMNS = {
    "geo_scope": "VARCHAR(30) NOT NULL DEFAULT 'unknown'",
    "detected_states": "TEXT",
    "ai_state": "VARCHAR(100)",
    "location_status": "VARCHAR(30) NOT NULL DEFAULT 'pending'",
    "location_source": "VARCHAR(30)",
    "location_reviewed_at": "DATETIME",
    "location_review_note": "TEXT",
}

with sqlite3.connect(DB_PATH) as conn:
    existing = {
        row[1]
        for row in conn.execute("PRAGMA table_info(news_articles)")
    }

    if not existing:
        raise RuntimeError("news_articles table was not found.")

    added = []

    for column, definition in MISSING_COLUMNS.items():
        if column not in existing:
            conn.execute(
                f'ALTER TABLE news_articles ADD COLUMN "{column}" {definition}'
            )
            added.append(column)

    final_columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(news_articles)")
    }

    still_missing = set(MISSING_COLUMNS) - final_columns

    if still_missing:
        raise RuntimeError(f"Migration incomplete: {still_missing}")

print("Migration completed successfully.")
print("Added columns:", added if added else "None; already up to date.")
print("Database:", DB_PATH)
