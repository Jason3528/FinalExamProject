import os
import sqlite3

from dotenv import load_dotenv

load_dotenv()

DATABASE_PATH = os.getenv("DATABASE_PATH", "routes.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")

# Columns added after the first version of the schema. Existing databases
# get them through add_missing_columns() so no data has to be thrown away.
ADDED_COLUMNS = {
    "routes": {
        "start_time": "TEXT",
        "baseline_drive_minutes": "REAL",
    },
}


def get_db():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def add_missing_columns(conn):
    for table, columns in ADDED_COLUMNS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, definition in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def init_db():
    with open(SCHEMA_PATH) as f:
        schema = f.read()
    conn = get_db()
    conn.executescript(schema)
    add_missing_columns(conn)
    conn.commit()
    conn.close()
