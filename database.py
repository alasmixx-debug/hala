import sqlite3

DB_PATH = "hala.db"


def get_connection():
    """Open a connection to the database file."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row   # lets us read columns by name: row["phone"]
    return conn


def create_tables():
    """Create the tables if they don't exist yet. Safe to run every time."""
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT    NOT NULL,
                phone         TEXT    NOT NULL,
                address       TEXT    NOT NULL,
                total         REAL    NOT NULL,
                status        TEXT    NOT NULL DEFAULT 'received',
                created_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id  INTEGER NOT NULL REFERENCES orders(id),
                item_id   INTEGER NOT NULL,
                name_ar   TEXT    NOT NULL,
                name_en   TEXT    NOT NULL,
                qty       INTEGER NOT NULL,
                price     REAL    NOT NULL
            );
        """)