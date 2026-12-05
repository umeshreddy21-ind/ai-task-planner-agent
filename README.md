# Mini AI Task Planner

A beginner-friendly Streamlit app that turns a goal into a dated, day-by-day task plan. Gemini can generate tailored tasks; sample tasks keep the app usable without an API key.

## Setup

Python 3.10 or newer is recommended.

```powershell
cd task_planner
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and replace the example Gemini value with your API key. The app also works without it using a sample plan and a local assistant fallback.

## Run

```powershell
streamlit run app.py
```

## Features

- Generate an AI plan, then edit, delete, complete, or regenerate tasks.
- Use **Today & overdue** to focus on today's work and move a missed task to today in one click.
- See the plan on a real-date monthly calendar.
- Quick-add a task with its date, estimated time, and priority.
- Track a daily completion streak and review completion history.
- Download a CSV or a printable HTML plan (open the HTML and choose **Print / Save as PDF**).
- Ask the assistant about the selected goal and its saved task statuses.
- Each new visitor gets a separate workspace link; bookmark it to return to that workspace.

Workspace links are access links: anyone who has one can view and change its tasks. The app does not use user accounts or passwords, so do not put sensitive information in a plan.

## Storage and deployment

By default, data is stored in `task_planner.db` beside `app.py` using SQLite. This is convenient for local development. Streamlit Community Cloud does not guarantee that local files survive service resets.

For persistent cloud storage, create a PostgreSQL database with a provider such as Supabase or Neon, then add its connection URL as `DATABASE_URL`. Locally, put it in `.env`:

```dotenv
DATABASE_URL=postgresql://user:password@host:5432/database?sslmode=require
```

On Streamlit Community Cloud, add both values in **App settings → Secrets**:

```toml
GEMINI_API_KEY = "your_gemini_api_key"
DATABASE_URL = "postgresql://user:password@host:5432/database?sslmode=require"
```

Keep these secrets private and never commit `.env` or database credentials to GitHub. The app automatically uses PostgreSQL when `DATABASE_URL` is configured and SQLite otherwise. Existing SQLite databases are migrated on startup. Goals created before workspace links were added remain stored but are hidden from new workspaces.

## Project files

- `app.py` — Streamlit interface, dashboards, calendar, exports, and assistant
- `ai.py` — Gemini generation, JSON validation, and offline assistant
- `database.py` — SQLite and optional PostgreSQL storage
- `.env.example` — safe local configuration template
- `requirements.txt` — Python dependencies
