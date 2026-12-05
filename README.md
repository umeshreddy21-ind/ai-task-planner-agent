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

Create an account with an email and password, or sign in to an existing account. Every goal and task is scoped to the signed-in account, and new accounts start empty. Sign in again after starting a new browser session.

## Features

- Create an account and sign in with an email and password.
- Generate an AI plan, then edit, delete, complete, or regenerate tasks.
- Use **Today & overdue** to focus on today's work and move a missed task to today in one click.
- See the plan on a real-date monthly calendar.
- Quick-add a task with its date, estimated time, and priority.
- Track a daily completion streak and review completion history.
- Download a CSV or printable HTML plan (open the HTML and choose **Print / Save as PDF**).
- Ask the assistant about the selected goal and its saved task statuses.

Passwords are stored as salted PBKDF2 hashes. The app does not verify email ownership or provide password-reset email yet; an email address is used as a unique account name.

## Storage and deployment

By default, data is stored in `task_planner.db` beside `app.py` using SQLite. This is convenient for local development. Streamlit Community Cloud does not guarantee that local files survive service resets, so configure PostgreSQL for durable deployed accounts and tasks.

Create a PostgreSQL database with a provider such as Supabase or Neon, then set `DATABASE_URL`. Locally, add it to `.env`:

```dotenv
DATABASE_URL=postgresql://user:password@host:5432/database?sslmode=require
```

On Streamlit Community Cloud, add these in **App settings → Secrets**:

```toml
GEMINI_API_KEY = "your_gemini_api_key"
DATABASE_URL = "postgresql://user:password@host:5432/database?sslmode=require"
```

Keep secrets private and never commit `.env` or database credentials to GitHub. The app automatically uses PostgreSQL when `DATABASE_URL` is configured and SQLite otherwise. Existing databases are migrated on startup. Older shared goals with no account owner are preserved but hidden from signed-in users.

## Project files

- `app.py` — Streamlit interface, account forms, dashboards, calendar, exports, and assistant
- `ai.py` — Gemini generation, JSON validation, and offline assistant
- `database.py` — account hashing and SQLite/PostgreSQL storage
- `.env.example` — safe local configuration template
- `requirements.txt` — Python dependencies
