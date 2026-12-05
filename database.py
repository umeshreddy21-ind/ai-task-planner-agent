"""Database helpers for accounts, goals, and tasks."""

from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from typing import Iterator

from dotenv import load_dotenv


DB_PATH = Path(__file__).with_name("task_planner.db")
PASSWORD_ITERATIONS = 310_000
load_dotenv(Path(__file__).with_name(".env"))


def _derive_password(password: str, salt: bytes, iterations: int = PASSWORD_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def _hash_password(password: str) -> str:
    """Store a salted PBKDF2 hash; the plaintext password is never saved."""
    salt = secrets.token_bytes(16)
    digest = _derive_password(password, salt)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, count, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = _derive_password(password, bytes.fromhex(salt_hex), int(count))
        return hmac.compare_digest(actual.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


# Do comparable hash work for unknown emails to reduce account enumeration clues.
_DUMMY_HASH = _hash_password("not-a-real-account-password")


def _database_url() -> str:
    """Read an optional hosted PostgreSQL URL from env or Streamlit Secrets."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    try:
        import streamlit as st

        return str(st.secrets.get("DATABASE_URL", "")).strip()
    except Exception:
        return ""


class _Connection:
    """Keep SQL parameters identical for SQLite (?) and PostgreSQL (%s)."""

    def __init__(self, raw_connection, postgres: bool):
        self.raw = raw_connection
        self.postgres = postgres

    def execute(self, statement: str, params=()):
        if self.postgres:
            statement = statement.replace("?", "%s")
        return self.raw.execute(statement, params)

    def executemany(self, statement: str, params):
        if self.postgres:
            statement = statement.replace("?", "%s")
        return self.raw.executemany(statement, params)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[_Connection]:
    """Open the configured database and always commit or close cleanly.

    SQLite is the default. Set DATABASE_URL to use hosted PostgreSQL.
    Passing db_path explicitly always selects SQLite for local checks.
    """
    url = _database_url() if db_path is None else ""
    if url:
        import psycopg
        from psycopg.rows import dict_row

        raw = psycopg.connect(url, row_factory=dict_row)
        connection = _Connection(raw, postgres=True)
    else:
        raw = sqlite3.connect(str(db_path or DB_PATH))
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys = ON")
        connection = _Connection(raw, postgres=False)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _columns(connection: _Connection, table: str) -> set[str]:
    if connection.postgres:
        rows = connection.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", (table,)
        ).fetchall()
        return {row["column_name"] for row in rows}
    return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}


def initialize_database(db_path: str | Path | None = None) -> None:
    """Create tables and migrate earlier app databases without exposing old goals."""
    with get_connection(db_path) as connection:
        if connection.postgres:
            id_type = "BIGSERIAL PRIMARY KEY"
            foreign_id_type = "BIGINT"
        else:
            id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
            foreign_id_type = "INTEGER"

        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS users (
                id {id_type}, email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS goals (
                id {id_type}, user_id {foreign_id_type} REFERENCES users(id) ON DELETE CASCADE,
                description TEXT NOT NULL, days INTEGER NOT NULL,
                hours_per_day REAL NOT NULL, priority TEXT NOT NULL, deadline TEXT,
                start_date TEXT, workspace_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS tasks (
                id {id_type}, goal_id {foreign_id_type} NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
                description TEXT NOT NULL, day_number INTEGER NOT NULL,
                estimated_minutes INTEGER NOT NULL,
                priority TEXT NOT NULL CHECK(priority IN ('High', 'Medium', 'Low')),
                completed INTEGER NOT NULL DEFAULT 0, due_date TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )

        # Migrate legacy goals into a nullable owner column. Null-owned records
        # remain preserved but are not returned to any signed-in account.
        if "user_id" not in _columns(connection, "goals"):
            connection.execute(
                f"ALTER TABLE goals ADD COLUMN user_id {foreign_id_type} REFERENCES users(id) ON DELETE CASCADE"
            )
        if "start_date" not in _columns(connection, "goals"):
            connection.execute("ALTER TABLE goals ADD COLUMN start_date TEXT")
        if "workspace_id" not in _columns(connection, "goals"):
            connection.execute("ALTER TABLE goals ADD COLUMN workspace_id TEXT")
        if "due_date" not in _columns(connection, "tasks"):
            connection.execute("ALTER TABLE tasks ADD COLUMN due_date TEXT")

        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS completion_events (
                id {id_type}, goal_id {foreign_id_type} NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
                task_id {foreign_id_type}, task_description TEXT NOT NULL,
                completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )

        old_goals = connection.execute(
            "SELECT id, created_at FROM goals WHERE start_date IS NULL"
        ).fetchall()
        for row in old_goals:
            created = str(row["created_at"] or date.today().isoformat())[:10]
            connection.execute("UPDATE goals SET start_date = ? WHERE id = ?", (created, row["id"]))

        old_tasks = connection.execute(
            """SELECT tasks.id, tasks.day_number, goals.start_date
               FROM tasks JOIN goals ON goals.id = tasks.goal_id WHERE tasks.due_date IS NULL"""
        ).fetchall()
        for row in old_tasks:
            try:
                due = date.fromisoformat(str(row["start_date"])) + timedelta(days=int(row["day_number"]) - 1)
            except (TypeError, ValueError):
                due = date.today() + timedelta(days=max(0, int(row["day_number"]) - 1))
            connection.execute("UPDATE tasks SET due_date = ? WHERE id = ?", (due.isoformat(), row["id"]))


def register_user(email: str, password: str, db_path: str | Path | None = None) -> dict:
    """Create an account with a normalized email and salted password hash."""
    email = email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Enter a valid email address.")
    if not 8 <= len(password) <= 128:
        raise ValueError("Use a password between 8 and 128 characters.")
    password_hash = _hash_password(password)
    try:
        with get_connection(db_path) as connection:
            if connection.postgres:
                row = connection.execute(
                    "INSERT INTO users (email, password_hash) VALUES (?, ?) RETURNING id, email",
                    (email, password_hash),
                ).fetchone()
            else:
                cursor = connection.execute(
                    "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                    (email, password_hash),
                )
                row = {"id": cursor.lastrowid, "email": email}
    except Exception as error:
        if "unique" in str(error).lower() or "duplicate key" in str(error).lower():
            raise ValueError("An account with this email already exists. Try signing in.") from None
        raise
    return {"id": int(row["id"]), "email": row["email"]}


def authenticate_user(email: str, password: str, db_path: str | Path | None = None) -> dict | None:
    """Verify credentials and return the account identity, never its hash."""
    email = email.strip().lower()
    if len(password) > 128:
        _verify_password("invalid", _DUMMY_HASH)
        return None
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT id, email, password_hash FROM users WHERE email = ?", (email,)).fetchone()
    encoded = row["password_hash"] if row else _DUMMY_HASH
    if not _verify_password(password, encoded) or not row:
        return None
    return {"id": int(row["id"]), "email": row["email"]}


def get_goals(user_id: int, db_path: str | Path | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM goals WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_goal(goal_id: int, db_path: str | Path | None = None,
             user_id: int | None = None) -> dict | None:
    with get_connection(db_path) as connection:
        if user_id is None:
            row = connection.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
        else:
            row = connection.execute(
                "SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id)
            ).fetchone()
    return dict(row) if row else None


def create_goal(description: str, days: int, hours_per_day: float, priority: str,
                deadline: str | None = None, db_path: str | Path | None = None,
                start_date: str | None = None, user_id: int | None = None) -> int:
    start_date = start_date or date.today().isoformat()
    with get_connection(db_path) as connection:
        if connection.postgres:
            row = connection.execute(
                """INSERT INTO goals (description, days, hours_per_day, priority, deadline, start_date, user_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                (description, days, hours_per_day, priority, deadline, start_date, user_id),
            ).fetchone()
            return int(row["id"])
        cursor = connection.execute(
            """INSERT INTO goals (description, days, hours_per_day, priority, deadline, start_date, user_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (description, days, hours_per_day, priority, deadline, start_date, user_id),
        )
        return int(cursor.lastrowid)


def add_tasks(goal_id: int, tasks: list[dict], db_path: str | Path | None = None,
              user_id: int | None = None) -> None:
    """Save generated tasks with their calendar dates in one transaction."""
    with get_connection(db_path) as connection:
        if user_id is None:
            goal = connection.execute("SELECT start_date FROM goals WHERE id = ?", (goal_id,)).fetchone()
        else:
            goal = connection.execute(
                "SELECT start_date FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id)
            ).fetchone()
        if not goal:
            raise ValueError("Cannot add tasks because the goal does not exist for this account.")
        start = date.fromisoformat(str(goal["start_date"]))
        rows = []
        for task in tasks:
            day_number = int(task["day"])
            due_date = (start + timedelta(days=day_number - 1)).isoformat()
            rows.append((goal_id, task["description"], day_number, int(task["duration_minutes"]),
                         task["priority"], due_date))
        connection.executemany(
            """INSERT INTO tasks (goal_id, description, day_number, estimated_minutes, priority, due_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            rows,
        )


def create_task(goal_id: int, description: str, due_date: str, estimated_minutes: int,
                priority: str, db_path: str | Path | None = None,
                user_id: int | None = None) -> None:
    """Add a task entered manually by the user."""
    goal = get_goal(goal_id, db_path, user_id=user_id)
    if not goal:
        raise ValueError("Cannot add a task because the goal does not exist for this account.")
    start = date.fromisoformat(str(goal["start_date"]))
    day_number = max(1, (date.fromisoformat(due_date) - start).days + 1)
    with get_connection(db_path) as connection:
        connection.execute(
            """INSERT INTO tasks (goal_id, description, day_number, estimated_minutes, priority, due_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (goal_id, description, day_number, estimated_minutes, priority, due_date),
        )


def get_tasks(goal_id: int, db_path: str | Path | None = None,
              user_id: int | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        if user_id is None:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE goal_id = ? ORDER BY due_date, day_number, id", (goal_id,)
            ).fetchall()
        else:
            rows = connection.execute(
                """SELECT tasks.* FROM tasks JOIN goals ON goals.id = tasks.goal_id
                   WHERE tasks.goal_id = ? AND goals.user_id = ? ORDER BY due_date, day_number, tasks.id""",
                (goal_id, user_id),
            ).fetchall()
    return [dict(row) for row in rows]


def reschedule_task(task_id: int, due_date: str, db_path: str | Path | None = None,
                    user_id: int | None = None) -> None:
    with get_connection(db_path) as connection:
        if user_id is None:
            row = connection.execute(
                """SELECT tasks.goal_id, goals.start_date FROM tasks
                   JOIN goals ON goals.id = tasks.goal_id WHERE tasks.id = ?""", (task_id,)
            ).fetchone()
        else:
            row = connection.execute(
                """SELECT tasks.goal_id, goals.start_date FROM tasks
                   JOIN goals ON goals.id = tasks.goal_id
                   WHERE tasks.id = ? AND goals.user_id = ?""", (task_id, user_id)
            ).fetchone()
        if not row:
            return
        day_number = max(1, (date.fromisoformat(due_date) - date.fromisoformat(str(row["start_date"]))).days + 1)
        connection.execute("UPDATE tasks SET due_date = ?, day_number = ? WHERE id = ?",
                           (due_date, day_number, task_id))


def set_task_completed(task_id: int, completed: bool, completed_at: str | None = None,
                       db_path: str | Path | None = None, user_id: int | None = None) -> None:
    with get_connection(db_path) as connection:
        if user_id is None:
            task = connection.execute(
                "SELECT goal_id, description, completed FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        else:
            task = connection.execute(
                """SELECT tasks.goal_id, tasks.description, tasks.completed FROM tasks
                   JOIN goals ON goals.id = tasks.goal_id
                   WHERE tasks.id = ? AND goals.user_id = ?""", (task_id, user_id)
            ).fetchone()
        if not task:
            return
        was_completed = bool(task["completed"])
        connection.execute("UPDATE tasks SET completed = ? WHERE id = ?", (int(completed), task_id))
        if completed and not was_completed:
            connection.execute(
                """INSERT INTO completion_events (goal_id, task_id, task_description, completed_at)
                   VALUES (?, ?, ?, ?)""",
                (task["goal_id"], task_id, task["description"], completed_at or date.today().isoformat()),
            )


def get_completion_history(goal_id: int, db_path: str | Path | None = None,
                           user_id: int | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        if user_id is None:
            rows = connection.execute(
                """SELECT task_id, task_description, completed_at FROM completion_events
                   WHERE goal_id = ? ORDER BY completed_at DESC, id DESC""", (goal_id,)
            ).fetchall()
        else:
            rows = connection.execute(
                """SELECT events.task_id, events.task_description, events.completed_at
                   FROM completion_events AS events JOIN goals ON goals.id = events.goal_id
                   WHERE events.goal_id = ? AND goals.user_id = ?
                   ORDER BY events.completed_at DESC, events.id DESC""", (goal_id, user_id)
            ).fetchall()
    return [dict(row) for row in rows]


def update_task_description(task_id: int, description: str, db_path: str | Path | None = None,
                            user_id: int | None = None) -> None:
    with get_connection(db_path) as connection:
        if user_id is None:
            connection.execute("UPDATE tasks SET description = ? WHERE id = ?", (description, task_id))
        else:
            connection.execute(
                """UPDATE tasks SET description = ? WHERE id = ? AND goal_id IN
                   (SELECT id FROM goals WHERE user_id = ?)""", (description, task_id, user_id)
            )


def delete_task(task_id: int, db_path: str | Path | None = None,
                user_id: int | None = None) -> None:
    # History is intentionally retained as a record of completed work.
    with get_connection(db_path) as connection:
        if user_id is None:
            connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        else:
            connection.execute(
                """DELETE FROM tasks WHERE id = ? AND goal_id IN
                   (SELECT id FROM goals WHERE user_id = ?)""", (task_id, user_id)
            )


def delete_goal_tasks(goal_id: int, db_path: str | Path | None = None,
                      user_id: int | None = None) -> None:
    # Keep completion events when a plan is regenerated so the streak survives.
    with get_connection(db_path) as connection:
        if user_id is None:
            connection.execute("DELETE FROM tasks WHERE goal_id = ?", (goal_id,))
        else:
            connection.execute(
                "DELETE FROM tasks WHERE goal_id = ? AND goal_id IN (SELECT id FROM goals WHERE user_id = ?)",
                (goal_id, user_id),
            )
