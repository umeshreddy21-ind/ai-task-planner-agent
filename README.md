# Mini AI Task Planner

A small Streamlit app that turns a goal into a day-by-day task plan. It uses Gemini when an API key is configured and creates a sample plan when the key is missing or the API is unavailable. Goals and tasks are stored in SQLite, so they remain after restarting the app.

## Setup

Python 3.10 or newer is recommended.

```powershell
cd task_planner
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and replace the example value with your Gemini API key. The app also works without a key using sample plans and a local assistant fallback.

## Run

```powershell
streamlit run app.py
```

Streamlit prints the local address to open in your browser. The SQLite database (`task_planner.db`) is created beside `app.py` on first run.

## Deploy on Streamlit Community Cloud

Push this folder to a GitHub repository, then create an app at [share.streamlit.io](https://share.streamlit.io). Select the repository, branch, and `app.py` as the entrypoint. Under Advanced settings → Secrets, add:

```toml
GEMINI_API_KEY = "your_gemini_api_key"
```

Keep the key in the host's Secrets settings; do not commit it to GitHub. The app still runs in sample mode when no key is configured.

**Storage note:** Community Cloud does not guarantee that local files persist. The SQLite database may be removed during a service reset, so use this deployment for demos unless you replace SQLite with a hosted persistent database.

## Use

Enter a goal, number of days, hours available per day, and overall priority in the sidebar. Optionally add a calendar deadline. Generate a plan, mark tasks complete, edit or delete them, or regenerate the plan. The assistant uses the currently selected goal's saved task data.

## Project files

- `app.py` — Streamlit interface and task dashboard
- `ai.py` — Gemini plan generation, JSON validation, and offline fallback
- `database.py` — SQLite storage and task operations
- `.env.example` — API key template
- `requirements.txt` — Python dependencies
