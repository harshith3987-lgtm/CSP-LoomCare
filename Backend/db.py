import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from dotenv import load_dotenv

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(CURRENT_DIR, ".env"))

DB_PATH = os.environ.get("LOOMCARE_DB_PATH", os.path.join(CURRENT_DIR, "loomcare.db"))


def _get_database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def is_postgres() -> bool:
    return _get_database_url().startswith("postgresql://")


def get_db_backend_name() -> str:
    return "postgres" if is_postgres() else "sqlite"


def _format_ts(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _row_to_dict(row) -> Optional[dict]:
    if row is None:
        return None
    data = dict(row)
    if "created_at" in data:
        data["created_at"] = _format_ts(data["created_at"])
    return data


@contextmanager
def get_conn():
    if is_postgres():
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(_get_database_url(), row_factory=dict_row)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        db_path = os.environ.get("LOOMCARE_DB_PATH", DB_PATH)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _ph() -> str:
    return "%s" if is_postgres() else "?"


def init_db() -> None:
    with get_conn() as conn:
        if is_postgres():
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    email TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    password_hash TEXT,
                    auth_provider TEXT NOT NULL DEFAULT 'local',
                    google_sub TEXT UNIQUE,
                    avatar_url TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower
                ON users (LOWER(email))
                """
            )
        else:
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


def serialize_user(row) -> dict:
    data = _row_to_dict(row) if not isinstance(row, dict) else dict(row)
    return {
        "id": data["id"],
        "email": data["email"],
        "full_name": data["full_name"],
        "auth_provider": data["auth_provider"],
        "avatar_url": data.get("avatar_url"),
        "created_at": _format_ts(data.get("created_at")),
    }


def get_user_by_email(email: str) -> Optional[dict]:
    ph = _ph()
    norm_email = email.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT * FROM users WHERE LOWER(email) = {ph}", (norm_email,)
        ).fetchone()
    return _row_to_dict(row)


def get_user_by_google_sub(google_sub: str) -> Optional[dict]:
    ph = _ph()
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT * FROM users WHERE google_sub = {ph}", (google_sub,)
        ).fetchone()
    return _row_to_dict(row)


def get_user_by_id(user_id: int) -> Optional[dict]:
    ph = _ph()
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT * FROM users WHERE id = {ph}", (user_id,)
        ).fetchone()
    return _row_to_dict(row)


def create_local_user(email: str, full_name: str, password_hash: str) -> dict:
    ph = _ph()
    norm_email = email.strip().lower()
    with get_conn() as conn:
        if is_postgres():
            row = conn.execute(
                f"""
                INSERT INTO users (email, full_name, password_hash, auth_provider)
                VALUES ({ph}, {ph}, {ph}, 'local')
                RETURNING *
                """,
                (norm_email, full_name.strip(), password_hash),
            ).fetchone()
        else:
            cur = conn.execute(
                f"""
                INSERT INTO users (email, full_name, password_hash, auth_provider)
                VALUES ({ph}, {ph}, {ph}, 'local')
                """,
                (norm_email, full_name.strip(), password_hash),
            )
            row = conn.execute(
                f"SELECT * FROM users WHERE id = {ph}", (cur.lastrowid,)
            ).fetchone()
    return _row_to_dict(row)


def create_google_user(
    email: str, full_name: str, google_sub: str, avatar_url: Optional[str] = None
) -> dict:
    ph = _ph()
    norm_email = email.strip().lower()
    clean_name = full_name.strip() or norm_email.split("@")[0]
    with get_conn() as conn:
        if is_postgres():
            row = conn.execute(
                f"""
                INSERT INTO users (email, full_name, auth_provider, google_sub, avatar_url)
                VALUES ({ph}, {ph}, 'google', {ph}, {ph})
                RETURNING *
                """,
                (norm_email, clean_name, google_sub, avatar_url),
            ).fetchone()
        else:
            cur = conn.execute(
                f"""
                INSERT INTO users (email, full_name, auth_provider, google_sub, avatar_url)
                VALUES ({ph}, {ph}, 'google', {ph}, {ph})
                """,
                (norm_email, clean_name, google_sub, avatar_url),
            )
            row = conn.execute(
                f"SELECT * FROM users WHERE id = {ph}", (cur.lastrowid,)
            ).fetchone()
    return _row_to_dict(row)


def link_google_to_user(
    user_id: int,
    google_sub: str,
    avatar_url: Optional[str] = None,
    full_name: Optional[str] = None,
) -> dict:
    ph = _ph()
    with get_conn() as conn:
        existing = conn.execute(
            f"SELECT * FROM users WHERE id = {ph}", (user_id,)
        ).fetchone()
        existing_d = _row_to_dict(existing) or {}
        new_provider = "both" if existing_d.get("password_hash") else "google"
        new_avatar = avatar_url or existing_d.get("avatar_url")
        new_name = existing_d.get("full_name") or full_name or ""
        if is_postgres():
            row = conn.execute(
                f"""
                UPDATE users
                SET google_sub = {ph}, auth_provider = {ph}, avatar_url = {ph}, full_name = {ph}
                WHERE id = {ph}
                RETURNING *
                """,
                (google_sub, new_provider, new_avatar, new_name, user_id),
            ).fetchone()
        else:
            conn.execute(
                f"""
                UPDATE users
                SET google_sub = {ph}, auth_provider = {ph}, avatar_url = {ph}, full_name = {ph}
                WHERE id = {ph}
                """,
                (google_sub, new_provider, new_avatar, new_name, user_id),
            )
            row = conn.execute(
                f"SELECT * FROM users WHERE id = {ph}", (user_id,)
            ).fetchone()
    return _row_to_dict(row)


def list_users(search: str = "") -> list[dict]:
    ph = _ph()
    term = search.strip().lower()
    with get_conn() as conn:
        if term:
            like = f"%{term}%"
            rows = conn.execute(
                f"""
                SELECT * FROM users
                WHERE LOWER(full_name) LIKE {ph}
                   OR LOWER(email) LIKE {ph}
                   OR LOWER(auth_provider) LIKE {ph}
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
        d = _row_to_dict(row)
        key = d["auth_provider"]
        if key in counts:
            counts[key] = int(d["cnt"])
    counts["total"] = sum(counts.values())
    return counts


def delete_user_by_id(user_id: int) -> bool:
    ph = _ph()
    with get_conn() as conn:
        cur = conn.execute(f"DELETE FROM users WHERE id = {ph}", (user_id,))
        return cur.rowcount > 0
