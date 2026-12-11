import os
import sqlite3

from config import DB_PATH

SKEMA = """
CREATE TABLE IF NOT EXISTS pageviews_raw (
    tanggal      TEXT PRIMARY KEY,          -- YYYY-MM-DD
    diambil_pada TEXT NOT NULL,             -- waktu UTC pengambilan
    json_mentah  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pageviews_top (
    tanggal TEXT    NOT NULL,
    judul   TEXT    NOT NULL,
    views   INTEGER NOT NULL,
    rank    INTEGER NOT NULL,
    PRIMARY KEY (tanggal, judul)
);
CREATE INDEX IF NOT EXISTS idx_pv_judul ON pageviews_top (judul);

CREATE TABLE IF NOT EXISTS recent_changes (
    event_id   TEXT PRIMARY KEY,
    waktu      TEXT NOT NULL,               -- ISO 8601 UTC
    judul      TEXT NOT NULL,
    tipe       TEXT,                        -- edit / new / log / categorize
    namespace  INTEGER,
    pengguna   TEXT,
    is_bot     INTEGER,
    is_minor   INTEGER,
    komentar   TEXT,
    ukuran_lama INTEGER,
    ukuran_baru INTEGER
);
CREATE INDEX IF NOT EXISTS idx_rc_waktu ON recent_changes (waktu);
"""


def get_conn(path: str = None) -> sqlite3.Connection:
    path = path or DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db(path: str = None) -> sqlite3.Connection:
    conn = get_conn(path)
    conn.executescript(SKEMA)
    conn.commit()
    return conn


if __name__ == "__main__":
    c = init_db()
    print("Database siap di:", DB_PATH)
    c.close()
