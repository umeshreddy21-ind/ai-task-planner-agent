"""Gemini helpers, response validation, and offline fallbacks."""

import json
import os
from collections import defaultdict
from datetime import date

from dotenv import load_dotenv

load_dotenv()

MODEL_NAME = "gemini-3.8-flash"
PRIORITIES = {"High", "Medium", "Low"}


def _validate_plan(raw: str, days: int, hours_per_day: float) -> list[dict]:
    """Parse and validate the model response before saving any task."""
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError("The response must contain a tasks list.")
    if not data["tasks"] or len(data["tasks"]) > 40:
        raise ValueError("The task count is outside the allowed range.")

    clean_tasks = []
    daily_minutes: dict[int, int] = defaultdict(int)
    for item in data["tasks"]:
        if not isinstance(item, dict):
            raise ValueError("Each task must be an object.")
        description = item.get("description")
        day = item.get("day")
        duration = item.get("duration_minutes")
        priority = item.get("priority")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Every task needs a description.")
        if not isinstance(day, int) or isinstance(day, bool) or not 1 <= day <= days:
            raise ValueError("A task has a day outside the goal timeline.")
        if not isinstance(duration, int) or isinstance(duration, bool) or not 5 <= duration <= 1440:
            raise ValueError("A task has an invalid duration.")
        if priority not in PRIORITIES:
            raise ValueError("A task has an invalid priority.")
        daily_minutes[day] += duration
        clean_tasks.append({
            "description": description.strip()[:500],
            "day": day,
            "duration_minutes": duration,
            "priority": priority,
        })
    if any(total > hours_per_day * 60 for total in daily_minutes.values()):
        raise ValueError("The plan exceeds the available time on at least one day.")
    return clean_tasks


def _get_api_key() -> str:
    """Read a local .env key or a key configured in Streamlit Cloud Secrets."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st

        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        # No Streamlit secrets file is expected during local sample-mode use.
        return ""


def sample_plan(goal: str, days: int, hours_per_day: float, priority: str) -> list[dict]:
    """Build a simple plan when no API key is set or Gemini is unavailable."""
    minutes_per_day = max(15, int(hours_per_day * 60))
    templates = [
        ("Break the goal into smaller parts and gather what you need", "High"),
        ("Work through the first important section", "High"),
        ("Continue with the next section and write brief notes", "Medium"),
        ("Review your progress and practice the hardest parts", "High"),
        ("Complete a practice run and note anything left to improve", "Medium"),
        ("Review your notes and finish any remaining work", "Low"),
    ]
    task_count = min(days, len(templates))
    tasks = []
    for day in range(1, task_count + 1):
        text, task_priority = templates[day - 1]
        tasks.append({
            "description": f"{text} for: {goal.strip()[:100]}",
            "day": day,
            "duration_minutes": min(minutes_per_day, 60),
            "priority": priority if day == 1 else task_priority,
        })
    return tasks


def generate_plan(goal: str, days: int, hours_per_day: float, priority: str) -> tuple[list[dict], bool, str | None]:
    """Return (tasks, used_gemini, fallback_reason)."""
    api_key = _get_api_key()
    if not api_key:
        return sample_plan(goal, days, hours_per_day, priority), False, "No GEMINI_API_KEY is set."

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        prompt = f"""Create a practical day-by-day task plan for this goal: {goal}
Timeline: {days} days. Available study/work time: {hours_per_day} hours each day.
Overall priority: {priority}.
Break it into concrete, ordered tasks. Spread tasks across the timeline where useful.
Keep the sum of durations for each day at or below {int(hours_per_day * 60)} minutes.
Use short descriptions that include a clear action. Give every task a priority of High, Medium, or Low.
Return JSON only in this exact shape: {{"tasks":[{{"description":"...","day":1,"duration_minutes":30,"priority":"High"}}]}}"""
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_schema": {
                    "type": "OBJECT",
                    "required": ["tasks"],
                    "properties": {
                        "tasks": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "required": ["description", "day", "duration_minutes", "priority"],
                                "properties": {
                                    "description": {"type": "STRING"},
                                    "day": {"type": "INTEGER"},
                                    "duration_minutes": {"type": "INTEGER"},
                                    "priority": {"type": "STRING", "enum": ["High", "Medium", "Low"]},
                                },
                            },
                        }
                    },
                },
            },
        )
        return _validate_plan(response.text or "", days, hours_per_day), True, None
    except Exception as error:
        # Keep the app usable during network, quota, SDK, and malformed-response errors.
        message = str(error).strip().splitlines()[0] if str(error).strip() else "Gemini could not create the plan."
        return sample_plan(goal, days, hours_per_day, priority), False, message[:180]


def _offline_answer(question: str, tasks: list[dict]) -> str:
    pending = [task for task in tasks if not task["completed"]]
    completed = [task for task in tasks if task["completed"]]
    if not tasks:
        return "There are no saved tasks for this goal yet. Generate a plan to get started."
    if not pending:
        return f"You have completed all {len(tasks)} saved tasks. Nice work—review your goal and decide what to tackle next."

    q = question.lower()
    if "important" in q or "priority" in q:
        top = sorted(pending, key=lambda t: (PRIORITIES.get(t["priority"], "Low") != "High", t.get("due_date", "9999"), t["day_number"]))[0]
        due_label = top.get("due_date") or f"Day {top['day_number']}"
        return f"Your next highest-priority task is due {due_label}: {top['description']} ({top['priority']} priority, {top['estimated_minutes']} min)."
    if "today" in q:
        today = date.today().isoformat()
        todays = [task for task in pending if task.get("due_date", today) <= today]
        if not todays:
            next_date = min(task.get("due_date", "9999") for task in pending)
            todays = [task for task in pending if task.get("due_date") == next_date]
            return f"Nothing is due today. Your next planned work is for {next_date}: {todays[0]['description']}."
        titles = "; ".join(task["description"] for task in todays[:3])
        return f"You have {len(todays)} task(s) due today or overdue. Start with: {titles}."
    if "finish" in q or "pending" in q or "how" in q:
        first_day = min(task["day_number"] for task in pending)
        count = len(pending)
        return f"You have {count} pending task(s) and {len(completed)} completed. Start with the {pending[0]['priority'].lower()}-priority task on Day {first_day}, work through one day at a time, and mark each task done as you finish it."
    due_label = pending[0].get("due_date") or f"Day {pending[0]['day_number']}"
    return f"You have {len(pending)} pending task(s). The next one is due {due_label}: {pending[0]['description']}."


def answer_question(question: str, goal: dict, tasks: list[dict]) -> tuple[str, bool]:
    """Answer based on saved tasks; fall back to a grounded local response."""
    api_key = _get_api_key()
    if api_key:
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            task_context = [
                {
                    "day": task["day_number"],
                    "due_date": task.get("due_date"),
                    "description": task["description"],
                    "duration_minutes": task["estimated_minutes"],
                    "priority": task["priority"],
                    "status": "completed" if task["completed"] else "pending",
                }
                for task in tasks
            ]
            prompt = f"""You are a concise task planning assistant. Answer the user's question using only this saved goal and task data.
Do not invent tasks or claim work is complete unless the data says so. If asked what to do today, use the current date {date.today().isoformat()} and prioritize pending tasks due today or overdue. If none are due, say when the next task is scheduled.
Goal: {goal['description']}
Tasks JSON: {json.dumps(task_context, ensure_ascii=False)}
Question: {question}"""
            response = client.models.generate_content(model=MODEL_NAME, contents=prompt)
            if response.text and response.text.strip():
                return response.text.strip(), True
        except Exception:
            pass
    return _offline_answer(question, tasks), False

