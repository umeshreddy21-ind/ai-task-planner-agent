"""Small SQLite data layer for the task planner."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


DB_PATH = Path(__file__).with_name("task_planner.db")


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a database connection and always commit or close it cleanly."""
    connection = sqlite3.connect(str(db_path or DB_PATH))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(db_path: str | Path | None = None) -> None:
    """Create the goals and tasks tables the first time the app runs."""
    with get_connection(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                days INTEGER NOT NULL,
                hours_per_day REAL NOT NULL,
                priority TEXT NOT NULL,
                deadline TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
                description TEXT NOT NULL,
                day_number INTEGER NOT NULL,
                estimated_minutes INTEGER NOT NULL,
                priority TEXT NOT NULL CHECK(priority IN ('High', 'Medium', 'Low')),
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )


def create_goal(description: str, days: int, hours_per_day: float, priority: str,
                deadline: str | None = None, db_path: str | Path | None = None) -> int:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO goals (description, days, hours_per_day, priority, deadline) VALUES (?, ?, ?, ?, ?)",
            (description, days, hours_per_day, priority, deadline),
        )
        return int(cursor.lastrowid)


def get_goals(db_path: str | Path | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT * FROM goals ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def get_goal(goal_id: int, db_path: str | Path | None = None) -> dict | None:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    return dict(row) if row else None


def add_tasks(goal_id: int, tasks: list[dict], db_path: str | Path | None = None) -> None:
    """Save generated tasks in one transaction."""
    with get_connection(db_path) as connection:
        connection.executemany(
            """INSERT INTO tasks (goal_id, description, day_number, estimated_minutes, priority)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (goal_id, task["description"], task["day"], task["duration_minutes"], task["priority"])
                for task in tasks
            ],
        )


def get_tasks(goal_id: int, db_path: str | Path | None = None) -> list[dict]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM tasks WHERE goal_id = ? ORDER BY day_number, id", (goal_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def set_task_completed(task_id: int, completed: bool, db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        connection.execute("UPDATE tasks SET completed = ? WHERE id = ?", (int(completed), task_id))


def update_task_description(task_id: int, description: str, db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        connection.execute("UPDATE tasks SET description = ? WHERE id = ?", (description, task_id))


def delete_task(task_id: int, db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def delete_goal_tasks(goal_id: int, db_path: str | Path | None = None) -> None:
    with get_connection(db_path) as connection:
        connection.execute("DELETE FROM tasks WHERE goal_id = ?", (goal_id,))

