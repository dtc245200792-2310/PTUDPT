import json
import sqlite3
from contextlib import closing
from pathlib import Path


def initialize_database(database_path: str) -> None:
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                payload TEXT NOT NULL
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS orders_created_at ON orders(created_at DESC)"
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )"""
        )


def save_order(database_path: str, order: dict) -> None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute(
            """INSERT INTO orders (id, created_at, status, payload)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   status = excluded.status,
                   payload = excluded.payload""",
            (order["id"], order["created_at"], order["status"], json.dumps(order, ensure_ascii=False)),
        )


def get_order(database_path: str, order_id: str) -> dict | None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        row = connection.execute(
            "SELECT payload FROM orders WHERE id = ?", (order_id,)
        ).fetchone()
    return json.loads(row[0]) if row else None


def list_orders(database_path: str, search: str = "", status: str = "") -> list[dict]:
    with closing(sqlite3.connect(database_path)) as connection:
        rows = connection.execute(
            "SELECT payload FROM orders ORDER BY created_at DESC"
        ).fetchall()

    normalized_search = search.strip().lower()
    normalized_status = status.strip().lower()
    orders = [json.loads(row[0]) for row in rows]

    if normalized_status:
        orders = [order for order in orders if order.get("status") == normalized_status]

    if normalized_search:
        filtered = []
        for order in orders:
            searchable = " ".join([
                str(order.get("id", "")),
                str(order.get("customer_name", "")),
                str(order.get("customer_email", "")),
            ]).lower()
            if normalized_search in searchable:
                filtered.append(order)
        orders = filtered

    return orders


def delete_order(database_path: str, order_id: str) -> bool:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        cursor = connection.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    return cursor.rowcount > 0


def save_user(database_path: str, user: dict) -> None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute(
            """INSERT INTO users (username, display_name, password_hash, role, created_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(username) DO UPDATE SET
                   display_name = excluded.display_name,
                   password_hash = excluded.password_hash,
                   role = excluded.role,
                   created_at = excluded.created_at""",
            (user["username"], user["display_name"], user["password_hash"], user["role"], user["created_at"]),
        )


def get_user(database_path: str, username: str) -> dict | None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        row = connection.execute(
            "SELECT id, username, display_name, role, created_at FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    return {
        "id": row[0],
        "username": row[1],
        "display_name": row[2],
        "role": row[3],
        "created_at": row[4],
    } if row else None


def create_user(database_path: str, username: str, display_name: str, password_hash: str, role: str, created_at: str) -> dict:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        cursor = connection.execute(
            "INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (username.lower(), display_name, password_hash, role, created_at),
        )
        return {"id": cursor.lastrowid, "username": username.lower(), "display_name": display_name, "role": role}


def get_user_by_username(database_path: str, username: str) -> dict | None:
    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT id, username, display_name, password_hash, role FROM users WHERE username = ?",
            (username.strip().lower(),),
        ).fetchone()
    if not row:
        return None
    return {"id": row[0], "username": row[1], "display_name": row[2], "password_hash": row[3], "role": row[4]}


def count_users(database_path: str) -> int:
    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute("SELECT COUNT(*) FROM users").fetchone()
    return row[0] if row else 0


def create_session(database_path: str, token: str, user_id: int, expires_at: str) -> None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("DELETE FROM sessions WHERE expires_at < ?", (utc_now_iso(),))
        connection.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires_at),
        )


def get_session_user(database_path: str, token: str) -> dict | None:
    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            """SELECT u.id, u.username, u.display_name, u.role, s.expires_at
               FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?""",
            (token,),
        ).fetchone()
    if not row:
        return None
    return {"id": row[0], "username": row[1], "display_name": row[2], "role": row[3], "expires_at": row[4]}


def delete_session(database_path: str, token: str) -> None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("DELETE FROM sessions WHERE token = ?", (token,))


def change_user_password(database_path: str, user_id: int, password_hash: str) -> None:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))


def utc_now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()