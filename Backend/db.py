import os
import sqlite3
from contextlib import contextmanager
from typing import Optional

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("LOOMCARE_DB_PATH", os.path.join(CURRENT_DIR, "loomcare.db"))


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                full_name TEXT NOT NULL,
                password_hash TEXT,
                auth_provider TEXT NOT NULL DEFAULT 'local',
                google_sub TEXT UNIQUE,
                avatar_url TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )


def serialize_user(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "auth_provider": row["auth_provider"],
        "avatar_url": row["avatar_url"],
        "created_at": row["created_at"],
    }


def get_user_by_email(email: str) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
        ).fetchone()


def get_user_by_google_sub(google_sub: str) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE google_sub = ?", (google_sub,)
        ).fetchone()


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def create_local_user(email: str, full_name: str, password_hash: str) -> sqlite3.Row:
    norm_email = email.strip().lower()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO users (email, full_name, password_hash, auth_provider)
            VALUES (?, ?, ?, 'local')
            """,
            (norm_email, full_name.strip(), password_hash),
        )
        return conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()


def create_google_user(
    email: str, full_name: str, google_sub: str, avatar_url: Optional[str] = None
) -> sqlite3.Row:
    norm_email = email.strip().lower()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO users (email, full_name, auth_provider, google_sub, avatar_url)
            VALUES (?, ?, 'google', ?, ?)
            """,
            (norm_email, full_name.strip() or norm_email.split("@")[0], google_sub, avatar_url),
        )
        return conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()


def link_google_to_user(
    user_id: int, google_sub: str, avatar_url: Optional[str] = None, full_name: Optional[str] = None
) -> sqlite3.Row:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        new_provider = "both" if row and row["password_hash"] else "google"
        new_avatar = avatar_url or (row["avatar_url"] if row else None)
        new_name = (row["full_name"] if row and row["full_name"] else full_name) or ""
        conn.execute(
            """
            UPDATE users
            SET google_sub = ?, auth_provider = ?, avatar_url = ?, full_name = ?
            WHERE id = ?
            """,
            (google_sub, new_provider, new_avatar, new_name, user_id),
        )
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def list_users(search: str = "") -> list[dict]:
    term = search.strip().lower()
    with get_conn() as conn:
        if term:
            like = f"%{term}%"
            rows = conn.execute(
                """
                SELECT * FROM users
                WHERE lower(full_name) LIKE ?
                   OR lower(email) LIKE ?
                   OR lower(auth_provider) LIKE ?
                ORDER BY id DESC
                """,
                (like, like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    return [serialize_user(r) for r in rows]


def get_user_counts() -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT auth_provider, COUNT(*) AS cnt FROM users GROUP BY auth_provider"
        ).fetchall()
    counts = {"local": 0, "google": 0, "both": 0}
    for row in rows:
        key = row["auth_provider"]
        if key in counts:
            counts[key] = int(row["cnt"])
    counts["total"] = sum(counts.values())
    return counts


def delete_user_by_id(user_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return cur.rowcount > 0
