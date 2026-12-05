"""Small SQLite/PostgreSQL data layer for the task planner."""

from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
import os
import sqlite3
from typing import Iterator

from dotenv import load_dotenv


DB_PATH = Path(__file__).with_name("task_planner.db")
load_dotenv(Path(__file__).with_name(".env"))


def _database_url() -> str:
    """Read an optional hosted PostgreSQL URL from env or Streamlit Secrets."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    try:
        import streamlit as st

        return str(st.secrets.get("DATABASE_URL", "")).strip()
    except Exception:
        # Local mode normally has no Streamlit secrets file.
        return ""


def database_mode() -> str:
    """Return a safe label for the configured storage backend."""
    return "Hosted PostgreSQL" if _database_url() else "SQLite"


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
    """Open the configured database and always commit or close it cleanly.

    SQLite is the default. Set DATABASE_URL to a hosted PostgreSQL connection
    string to keep data on a persistent database when deploying the app.
    Passing db_path explicitly always selects SQLite (useful for local checks).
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
    """Create tables and gently migrate databases made by earlier versions."""
    with get_connection(db_path) as connection:
        if connection.postgres:
            goal_id_type = "BIGSERIAL PRIMARY KEY"
            foreign_id_type = "BIGINT"
            event_id_type = "BIGSERIAL PRIMARY KEY"
        else:
            goal_id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
            foreign_id_type = "INTEGER"
            event_id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"

        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS goals (
                id {goal_id_type}, description TEXT NOT NULL, days INTEGER NOT NULL,
                hours_per_day REAL NOT NULL, priority TEXT NOT NULL, deadline TEXT,
                start_date TEXT, workspace_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS tasks (
                id {event_id_type}, goal_id {foreign_id_type} NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
                description TEXT NOT NULL, day_number INTEGER NOT NULL,
                estimated_minutes INTEGER NOT NULL,
                priority TEXT NOT NULL CHECK(priority IN ('High', 'Medium', 'Low')),
                completed INTEGER NOT NULL DEFAULT 0, due_date TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )

        # Add the new date columns to databases created by the original app.
        if "start_date" not in _columns(connection, "goals"):
            connection.execute("ALTER TABLE goals ADD COLUMN start_date TEXT")
        if "workspace_id" not in _columns(connection, "goals"):
            # Old shared goals are intentionally left unassigned. New visitor
            # workspaces will not inherit another user's existing tasks.
            connection.execute("ALTER TABLE goals ADD COLUMN workspace_id TEXT")
        if "due_date" not in _columns(connection, "tasks"):
            connection.execute("ALTER TABLE tasks ADD COLUMN due_date TEXT")

        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS completion_events (
                id {event_id_type}, goal_id {foreign_id_type} NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
                task_id {foreign_id_type}, task_description TEXT NOT NULL,
                completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )

        # Give older goals and tasks real dates without losing existing data.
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


def create_goal(description: str, days: int, hours_per_day: float, priority: str,
                deadline: str | None = None, db_path: str | Path | None = None,
                start_date: str | None = None, workspace_id: str = "default") -> int:
    start_date = start_date or date.today().isoformat()
    with get_connection(db_path) as connection:
        if connection.postgres:
            row = connection.execute(
                """INSERT INTO goals (description, days, hours_per_day, priority, deadline, start_date, workspace_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                (description, days, hours_per_day, priority, deadline, start_date, workspace_id),
            ).fetchone()
            return int(row["id"])
        cursor = connection.execute(
            """INSERT INTO goals (description, days, hours_per_day, priority, deadline, start_date, workspace_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (description, days, hours_per_day, priority, deadline, start_date, workspace_id),
        )
        return int(cursor.lastrowid)


def get_goals(db_path: str | Path | None = None, workspace_id: str = "default") -> list[dict]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM goals WHERE workspace_id = ? ORDER BY id DESC", (workspace_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_goal(goal_id: int, db_path: str | Path | None = None,
             workspace_id: str | None = None) -> dict | None:
    with get_connection(db_path) as connection:
        if workspace_id is None:
            row = connection.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
        else:
            row = connection.execute(
                "SELECT * FROM goals WHERE id = ? AND workspace_id = ?", (goal_id, workspace_id)
            ).fetchone()
    return dict(row) if row else None


def add_tasks(goal_id: int, tasks: list[dict], db_path: str | Path | None = None) -> None:
    """Save generated tasks with their calendar dates in one transaction."""
    with get_connection(db_path) as connection:
        goal = connection.execute("SELECT start_date FROM goals WHERE id = ?", (goal_id,)).fetchone()
        if not goal:
            raise ValueError("Cannot add tasks because the goal does not exist.")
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
                priority: str, db_path: str | Path | None = None) -> None:
    """Add a task entered manually by the user."""
    goal = get_goal(goal_id, db_path)
    if not goal:
        raise ValueError("Cannot add a task because the goal does not exist.")
    start = date.fromisoformat(str(goal["start_date"]))
    day_number = max(1, (date.fromisoformat(due_date) - start).days + 1)
    with get_connection(db_path) as connection:
        connection.execute(
            """INSERT INTO tasks (goal_id, description, day_number, estimated_minutes, priority, due_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (goal_id, description, day_number, estimated_minutes, priority, due_date),
        )


def get_tasks(goal_id: int, db_path: str | Path | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM tasks WHERE goal_id = ? ORDER BY due_date, day_number, id", (goal_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def reschedule_task(task_id: int, due_date: str, db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        row = connection.execute(
            """SELECT tasks.goal_id, goals.start_date FROM tasks
               JOIN goals ON goals.id = tasks.goal_id WHERE tasks.id = ?""", (task_id,)
        ).fetchone()
        if not row:
            return
        day_number = max(1, (date.fromisoformat(due_date) - date.fromisoformat(str(row["start_date"]))).days + 1)
        connection.execute("UPDATE tasks SET due_date = ?, day_number = ? WHERE id = ?",
                           (due_date, day_number, task_id))


def set_task_completed(task_id: int, completed: bool, completed_at: str | None = None,
                       db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        task = connection.execute(
            "SELECT goal_id, description, completed FROM tasks WHERE id = ?", (task_id,)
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


def get_completion_history(goal_id: int, db_path: str | Path | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            """SELECT task_id, task_description, completed_at FROM completion_events
               WHERE goal_id = ? ORDER BY completed_at DESC, id DESC""", (goal_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def update_task_description(task_id: int, description: str, db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        connection.execute("UPDATE tasks SET description = ? WHERE id = ?", (description, task_id))


def delete_task(task_id: int, db_path: str | Path | None = None) -> None:
    # History is intentionally retained as a record of completed work.
    with get_connection(db_path) as connection:
        connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def delete_goal_tasks(goal_id: int, db_path: str | Path | None = None) -> None:
    # Keep completion events when a plan is regenerated so the streak survives.
    with get_connection(db_path) as connection:
        connection.execute("DELETE FROM tasks WHERE goal_id = ?", (goal_id,))
