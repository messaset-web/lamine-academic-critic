import os
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

def _today():
    return datetime.now(ZoneInfo("Africa/Algiers")).date()

def _sqlite():
    path = os.getenv("VISIT_COUNTER_DB", os.path.join(os.path.dirname(__file__), "instance", "visits.sqlite3"))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    c = sqlite3.connect(path, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS visit_counter (id INTEGER PRIMARY KEY CHECK(id=1), total INTEGER NOT NULL)")
    c.execute("INSERT OR IGNORE INTO visit_counter VALUES (1, 0)")
    c.execute("CREATE TABLE IF NOT EXISTS visit_daily (visit_date TEXT PRIMARY KEY, total INTEGER NOT NULL)")
    return c

def _pg():
    import psycopg
    return psycopg.connect(DATABASE_URL, connect_timeout=10)

def _pg_init(c):
    c.execute("CREATE TABLE IF NOT EXISTS visit_counter (id SMALLINT PRIMARY KEY CHECK(id=1), total BIGINT NOT NULL)")
    c.execute("INSERT INTO visit_counter VALUES (1, 0) ON CONFLICT (id) DO NOTHING")
    c.execute("CREATE TABLE IF NOT EXISTS visit_daily (visit_date DATE PRIMARY KEY, total BIGINT NOT NULL)")

def increment_visit_count():
    day = _today()
    if DATABASE_URL:
        with _pg() as c:
            _pg_init(c)
            c.execute("UPDATE visit_counter SET total=total+1 WHERE id=1")
            c.execute("INSERT INTO visit_daily VALUES (%s,1) ON CONFLICT (visit_date) DO UPDATE SET total=visit_daily.total+1", (day,))
            return int(c.execute("SELECT total FROM visit_counter WHERE id=1").fetchone()[0])
    with _sqlite() as c:
        c.execute("UPDATE visit_counter SET total=total+1 WHERE id=1")
        c.execute("INSERT INTO visit_daily VALUES (?,1) ON CONFLICT(visit_date) DO UPDATE SET total=visit_daily.total+1", (day.isoformat(),))
        return int(c.execute("SELECT total FROM visit_counter WHERE id=1").fetchone()[0])

def get_visit_count():
    if DATABASE_URL:
        with _pg() as c:
            _pg_init(c)
            return int(c.execute("SELECT total FROM visit_counter WHERE id=1").fetchone()[0])
    with _sqlite() as c:
        return int(c.execute("SELECT total FROM visit_counter WHERE id=1").fetchone()[0])

def get_daily_visit_count():
    day = _today()
    if DATABASE_URL:
        with _pg() as c:
            _pg_init(c)
            row = c.execute("SELECT total FROM visit_daily WHERE visit_date=%s", (day,)).fetchone()
    else:
        with _sqlite() as c:
            row = c.execute("SELECT total FROM visit_daily WHERE visit_date=?", (day.isoformat(),)).fetchone()
    return int(row[0]) if row else 0

def get_visit_storage_status():
    return "postgresql" if DATABASE_URL else "temporary"
