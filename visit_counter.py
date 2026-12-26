"""Minimal privacy-preserving total visit counter.

Counts a browser as one visit per 30-minute window. No IP address, user-agent,
account, page content, or analytics events are stored.
"""
import os
import sqlite3


def _database_path():
    return os.getenv(
        "VISIT_COUNTER_DB",
        os.path.join(os.path.dirname(__file__), "instance", "visits.sqlite3"),
    )


def _connect():
    path = _database_path()
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS visit_counter "
        "(id INTEGER PRIMARY KEY CHECK (id = 1), total INTEGER NOT NULL)"
    )
    connection.execute(
        "INSERT OR IGNORE INTO visit_counter (id, total) VALUES (1, 0)"
    )
    return connection


def increment_visit_count():
    """Atomically add one new browser visit."""
    with _connect() as connection:
        connection.execute(
            "UPDATE visit_counter SET total = total + 1 WHERE id = 1"
        )
        row = connection.execute(
            "SELECT total FROM visit_counter WHERE id = 1"
        ).fetchone()
        return int(row[0])


def get_visit_count():
    """Return the total number of recorded visits."""
    with _connect() as connection:
        row = connection.execute(
            "SELECT total FROM visit_counter WHERE id = 1"
        ).fetchone()
        return int(row[0])
