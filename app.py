"""Streamlit interface for the Mini AI Task Planner."""

import calendar as calendar_lib
import csv
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
import html
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))
import ai
import database as db


def current_streak(events: list[dict], today: date | None = None) -> int:
    """Count consecutive local calendar days with at least one completed task."""
    today = today or date.today()
    completed_days = set()
    for event in events:
        try:
            completed_days.add(date.fromisoformat(str(event["completed_at"])[:10]))
        except (KeyError, ValueError):
            continue
    cursor = today if today in completed_days else today - timedelta(days=1)
    streak = 0
    while cursor in completed_days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def export_csv(tasks: list[dict]) -> str:
    """Create a simple spreadsheet-friendly task export."""
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Date", "Day", "Task", "Minutes", "Priority", "Status"])
    for task in tasks:
        writer.writerow([
            task.get("due_date", ""), task["day_number"], task["description"],
            task["estimated_minutes"], task["priority"],
            "Completed" if task["completed"] else "Pending",
        ])
    return output.getvalue()


def printable_html(goal: dict, tasks: list[dict]) -> str:
    """Build a standalone print-friendly plan the user can save as PDF."""
    rows = []
    for task in tasks:
        status = "✓ Completed" if task["completed"] else "□ Pending"
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(task.get('due_date', '')))}</td>"
            f"<td>{html.escape(task['description'])}</td>"
            f"<td>{task['estimated_minutes']} min</td>"
            f"<td>{html.escape(task['priority'])}</td>"
            f"<td>{status}</td></tr>"
        )
    safe_goal = html.escape(goal["description"])
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Task plan</title>
<style>body{{font:16px/1.5 Arial,sans-serif;max-width:1000px;margin:40px auto;padding:0 20px;color:#17243b}}h1{{line-height:1.2}}button{{padding:10px 16px;margin:12px 0 20px;border:0;border-radius:8px;background:#315fae;color:white;font-weight:bold;cursor:pointer}}table{{width:100%;border-collapse:collapse}}th,td{{padding:10px;text-align:left;border-bottom:1px solid #dce3eb}}th{{background:#f2f6fb}}@media print{{button{{display:none}}body{{margin:0;max-width:none}}}}</style></head>
<body><button onclick="window.print()">Print / Save as PDF</button><h1>{safe_goal}</h1>
<p>{goal['days']} day plan · {goal['hours_per_day']:g} hours per day</p>
<table><thead><tr><th>Date</th><th>Task</th><th>Time</th><th>Priority</th><th>Status</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></body></html>"""


def render_task(task: dict, today: date, allow_reschedule: bool = False) -> None:
    """Render one task with completion, edit, delete, and overdue actions."""
    due_text = str(task.get("due_date") or "")
    try:
        due = date.fromisoformat(due_text)
    except ValueError:
        due = today

    with st.container(key=f"task_card_{task['id']}"):
        col_check, col_text, col_priority, col_time = st.columns(
            [0.45, 5.3, 1.05, 0.8], vertical_alignment="center"
        )
        with col_check:
            checked = st.checkbox(
                "Completed", value=bool(task["completed"]), key=f"complete_{task['id']}",
                label_visibility="collapsed",
            )
            if checked != bool(task["completed"]):
                timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
                db.set_task_completed(task["id"], checked, completed_at=timestamp, user_id=user_id)
                st.rerun()
        with col_text:
            title = f"~~{task['description']}~~" if task["completed"] else f"**{task['description']}**"
            st.markdown(title)
            status = "Completed" if task["completed"] else f"Due {due.strftime('%a, %b')} {due.day}"
            st.caption(status)
        with col_priority:
            priority_class = task["priority"].lower() if task["priority"] in {"High", "Medium", "Low"} else "medium"
            st.markdown(f'<span class="priority-pill priority-{priority_class}">{html.escape(task["priority"])}</span>', unsafe_allow_html=True)
        with col_time:
            minutes = task["estimated_minutes"]
            time_label = f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m"
            st.caption(f"◷ {time_label}")

        if allow_reschedule and not task["completed"] and due < today:
            if st.button("↗ Move to today", key=f"move_today_{task['id']}"):
                db.reschedule_task(task["id"], today.isoformat(), user_id=user_id)
                st.session_state["plan_notice"] = "Task moved to today."
                st.rerun()

        with st.expander("✎  Edit or remove task"):
            edited = st.text_input("Task description", value=task["description"], key=f"edit_{task['id']}")
            edit_col, delete_col = st.columns(2)
            with edit_col:
                if st.button("Save changes", key=f"save_{task['id']}", disabled=not edited.strip()):
                    db.update_task_description(task["id"], edited.strip(), user_id=user_id)
                    st.rerun()
            with delete_col:
                if st.button("Delete task", key=f"delete_{task['id']}"):
                    db.delete_task(task["id"], user_id=user_id)
                    st.rerun()


st.set_page_config(
    page_title="Mini AI Task Planner", page_icon="✦", layout="wide",
    initial_sidebar_state="auto",
)
db.initialize_database()
if "workspace" in st.query_params:
    # Older builds used link-based workspaces. Account login now owns the data.
    st.query_params.clear()

st.markdown("""
<style>
:root { --ink:#17243b; --muted:#728097; --line:#e4eaf2; --mint:#42d6ad; --blue:#4c74ee; }
.stApp { background:linear-gradient(180deg,#f5f8fc 0%,#f8fafc 50%,#f3f7fb 100%); color:var(--ink); }
.block-container { max-width:1320px; padding:2rem 2rem 4rem; }
[data-testid="stHeader"] { background:transparent; }
[data-testid="stSidebar"] { background:linear-gradient(165deg,#13233d 0%,#173b56 60%,#155a5c 100%); border-right:1px solid #294865; }
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3 { color:#fff !important; letter-spacing:-.03em; }
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label,[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { color:#d3dfed !important; }
[data-testid="stSidebar"] textarea,[data-testid="stSidebar"] input { background:#f8fbff !important; color:#17243b !important; border:1px solid #dce5ef !important; border-radius:11px !important; }
[data-testid="stSidebar"] [data-baseweb="select"] { border-radius:11px; }
[data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button { min-height:46px; border-radius:12px; font-weight:700; box-shadow:0 8px 22px #071a3640; }
h1,h2,h3 { letter-spacing:-.035em; color:#17243b; }
.page-kicker { color:#58708f; font-size:.76rem; font-weight:800; letter-spacing:.15em; text-transform:uppercase; margin:.25rem 0 .55rem; }
.welcome-hero,.goal-hero { position:relative; overflow:hidden; border-radius:26px; padding:30px 34px; color:#fff; background:radial-gradient(circle at 80% 12%,#54d9b44a,transparent 28%),linear-gradient(125deg,#14233d 0%,#1d4260 58%,#167a72 100%); box-shadow:0 20px 45px #183b581d; }
.welcome-hero { padding:42px; }
.welcome-hero h1,.goal-hero h1 { color:#fff; margin:.5rem 0 .65rem; letter-spacing:-.045em; line-height:1.08; }
.welcome-hero h1 { font-size:clamp(2.3rem,5vw,4.2rem); max-width:760px; }
.goal-hero h1 { font-size:clamp(1.8rem,3.5vw,3rem); max-width:850px; word-break:break-word; }
.hero-eyebrow { color:#a7f0dd; font-size:.76rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; }
.hero-copy { max-width:720px; color:#d4e3f0; font-size:1.02rem; line-height:1.6; }
.hero-tags { display:flex; flex-wrap:wrap; gap:9px; margin-top:20px; }
.hero-tag { padding:7px 11px; border-radius:999px; border:1px solid #ffffff35; background:#ffffff12; color:#effcf9; font-size:.82rem; font-weight:650; }
.hero-flex { display:flex; align-items:center; justify-content:space-between; gap:26px; }
.ring-wrap { flex:0 0 134px; text-align:center; }
.progress-ring { width:118px; height:118px; margin:0 auto 9px; display:grid; place-items:center; border-radius:50%; background:conic-gradient(#65ebc6 var(--progress),#ffffff27 0); position:relative; }
.progress-ring:before { content:""; position:absolute; inset:9px; border-radius:50%; background:#193851; }
.ring-center { z-index:1; text-align:center; color:white; }
.ring-value { display:block; font-size:1.55rem; line-height:1; font-weight:800; }
.ring-caption { color:#c9e4e2; font-size:.76rem; }
.metric-grid { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:13px; margin:17px 0 25px; }
.metric-card { min-height:114px; position:relative; overflow:hidden; padding:17px 19px; border:1px solid var(--line); border-radius:18px; background:#fff; box-shadow:0 8px 24px #19375709; }
.metric-card:after { content:""; position:absolute; width:70px; height:70px; border-radius:50%; right:-16px; top:-24px; background:var(--wash,#eaf8f4); }
.metric-label { color:#77869b; font-size:.78rem; font-weight:750; letter-spacing:.04em; text-transform:uppercase; }
.metric-value { margin-top:7px; color:#17243b; font-size:2rem; line-height:1; font-weight:800; letter-spacing:-.05em; }
.metric-foot { margin-top:7px; color:#8b98aa; font-size:.76rem; }
.section-kicker { color:#71829a; font-size:.72rem; font-weight:800; letter-spacing:.15em; text-transform:uppercase; margin-bottom:4px; }
.section-title { color:#17243b; font-weight:800; letter-spacing:-.035em; font-size:1.25rem; margin:0 0 12px; }
.overview-card { height:100%; min-height:218px; padding:20px 22px; border:1px solid var(--line); border-radius:19px; background:#fff; box-shadow:0 10px 26px #19375709; }
.focus-eyebrow { color:#5475e8; font-size:.75rem; font-weight:800; letter-spacing:.12em; text-transform:uppercase; }
.focus-title { margin:12px 0 8px; color:#17243b; font-size:1.15rem; line-height:1.4; font-weight:750; }
.focus-meta { color:#75839a; font-size:.86rem; }
.priority-pill { display:inline-block; padding:5px 9px; border-radius:999px; font-size:.72rem; font-weight:800; letter-spacing:.02em; }
.priority-high { color:#a03e48; background:#fff0f0; }
.priority-medium { color:#93600a; background:#fff6df; }
.priority-low { color:#236d55; background:#e8f8ef; }
.load-row { display:grid; grid-template-columns:52px 1fr 45px; align-items:center; gap:10px; margin:10px 0; color:#728097; font-size:.78rem; }
.load-track { height:8px; overflow:hidden; border-radius:999px; background:#edf1f6; }
.load-fill { height:100%; border-radius:999px; background:linear-gradient(90deg,#64d9b5,#6f8af2); }
.day-header { display:flex; align-items:center; justify-content:space-between; gap:14px; padding:3px 2px 13px; }
.day-title { color:#17243b; font-size:1.13rem; font-weight:800; }
.day-subtitle { color:#7e8da1; font-size:.8rem; margin-top:3px; }
.day-count { padding:7px 10px; color:#4d6793; background:#edf4ff; border-radius:11px; font-size:.78rem; font-weight:750; white-space:nowrap; }
[class*="st-key-day_section_"] { background:#fff; border:1px solid #e4eaf2; border-radius:20px; padding:14px 18px 9px; margin:12px 0; box-shadow:0 9px 24px #19375708; }
[class*="st-key-task_card_"] { border-top:1px solid #edf1f6; padding:9px 0 4px; }
[class*="st-key-task_card_"] [data-testid="stMarkdownContainer"] p { margin-bottom:.1rem; }
[class*="st-key-task_card_"] [data-testid="stCaptionContainer"] { margin-top:-2px; }
.empty-steps { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; margin-top:17px; }
.empty-step { padding:20px; border:1px solid var(--line); border-radius:18px; background:#fff; }
.calendar-cell { min-height:122px; border:1px solid #e4eaf2; border-radius:12px; background:#fff; padding:8px; margin:3px 0; }
.calendar-cell-muted { opacity:.38; }
.history-item { padding:10px 13px; margin:7px 0; border:1px solid #e6ebf2; border-radius:12px; background:#fff; }
.step-number { color:#4a73e9; font-size:.78rem; font-weight:850; letter-spacing:.12em; }
.step-title { margin:8px 0 5px; color:#1a2a42; font-size:1.02rem; font-weight:800; }
.step-copy { color:#78869a; font-size:.88rem; line-height:1.5; }
div[data-testid="stExpander"] { border:1px solid #e8edf4; border-radius:13px; background:#fbfcfe; }
div[data-testid="stButton"] button { border-radius:11px; font-weight:700; }
[data-testid="stProgressBar"] > div > div { background:linear-gradient(90deg,#4bd2a7,#617ef0); }
@media (max-width:850px) { .block-container{padding:1.25rem 1rem 3rem;} .metric-grid{grid-template-columns:repeat(2,minmax(0,1fr));} .hero-flex{align-items:flex-start;} .ring-wrap{flex-basis:105px;} .progress-ring{width:94px;height:94px;} .empty-steps{grid-template-columns:1fr;} }
@media (max-width:560px) { .welcome-hero,.goal-hero{padding:24px 21px;border-radius:20px;} .hero-flex{display:block;} .ring-wrap{display:flex;align-items:center;gap:12px;margin-top:20px;text-align:left;} .progress-ring{margin:0;width:72px;height:72px;} .ring-value{font-size:1.1rem;} .metric-card{padding:14px;min-height:100px;} .metric-value{font-size:1.65rem;} }
</style>
""", unsafe_allow_html=True)


if not st.session_state.get("user_id"):
    st.markdown('<div class="page-kicker">YOUR OWN PLANNING SPACE</div>', unsafe_allow_html=True)
    st.markdown("""
    <section class="welcome-hero">
      <div class="hero-eyebrow">✦ MINI AI TASK PLANNER</div>
      <h1>Sign in to plan your next steps.</h1>
      <div class="hero-copy">Create an account or sign in to keep your goals, calendar, and progress in your own space. New accounts start empty.</div>
      <div class="hero-tags"><span class="hero-tag">✧ Separate account data</span><span class="hero-tag">◷ Pick up where you left off</span><span class="hero-tag">↗ Progress stays yours</span></div>
    </section>
    """, unsafe_allow_html=True)

    sign_in_tab, create_account_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form("login_form", clear_on_submit=True):
            login_email = st.text_input("Email address", max_chars=254, key="login_email")
            login_password = st.text_input("Password", type="password", max_chars=128, key="login_password")
            login_clicked = st.form_submit_button("Sign in", type="primary", use_container_width=True)
        if login_clicked:
            login_unavailable = False
            try:
                account = db.authenticate_user(login_email, login_password)
            except Exception:
                account = None
                login_unavailable = True
                st.error("Sign-in is temporarily unavailable. Please try again shortly.")
            if account:
                for state_key in ("selected_goal_id", "goal_selector", "assistant_goal_id", "chat_messages"):
                    st.session_state.pop(state_key, None)
                st.session_state["user_id"] = account["id"]
                st.session_state["user_email"] = account["email"]
                st.rerun()
            elif not login_unavailable:
                st.error("Email or password is incorrect.")

    with create_account_tab:
        with st.form("register_form", clear_on_submit=True):
            register_email = st.text_input("Email address", max_chars=254, key="register_email")
            register_password = st.text_input("Password (8–128 characters)", type="password", max_chars=128, key="register_password")
            confirm_password = st.text_input("Confirm password", type="password", max_chars=128, key="confirm_password")
            register_clicked = st.form_submit_button("Create account", type="primary", use_container_width=True)
        if register_clicked:
            if register_password != confirm_password:
                st.error("The passwords do not match.")
            else:
                try:
                    account = db.register_user(register_email, register_password)
                except ValueError as error:
                    st.error(str(error))
                except Exception:
                    st.error("Account creation is temporarily unavailable. Please try again shortly.")
                else:
                    for state_key in ("selected_goal_id", "goal_selector", "assistant_goal_id", "chat_messages"):
                        st.session_state.pop(state_key, None)
                    st.session_state["user_id"] = account["id"]
                    st.session_state["user_email"] = account["email"]
                    st.session_state["auth_notice"] = "Your account is ready. Start by creating a goal."
                    st.rerun()
    st.stop()

user_id = int(st.session_state["user_id"])
if auth_notice := st.session_state.pop("auth_notice", None):
    st.success(auth_notice)


with st.sidebar:
    st.title("✦ Mini Planner")
    st.caption("A little structure goes a long way.")
    st.caption(f"Signed in as {st.session_state['user_email']}")
    if st.button("Sign out", use_container_width=True):
        for state_key in ("user_id", "user_email", "selected_goal_id", "goal_selector", "assistant_goal_id", "chat_messages"):
            st.session_state.pop(state_key, None)
        st.rerun()
    with st.form("goal_form", clear_on_submit=True):
        st.subheader("Create a goal")
        goal_text = st.text_area(
            "What do you want to achieve?",
            placeholder="I have 5 days to prepare for my Python exam...",
            height=100,
        )
        days = st.number_input("Plan length (days)", min_value=1, max_value=365, value=5)
        hours = st.number_input("Available hours per day", min_value=0.25, max_value=24.0, value=2.0, step=0.25)
        priority = st.selectbox("Overall priority", ["High", "Medium", "Low"], index=1)
        has_deadline = st.checkbox("Add a calendar deadline")
        deadline = st.date_input("Deadline", min_value=date.today(), value=date.today()) if has_deadline else None
        submitted = st.form_submit_button("✦  Generate my plan", type="primary", use_container_width=True)

    if submitted:
        if not goal_text.strip():
            st.error("Describe your goal before generating a plan.")
        else:
            with st.spinner("Building your plan…"):
                goal_id = db.create_goal(
                    goal_text.strip(), int(days), float(hours), priority,
                    deadline.isoformat() if deadline else None, start_date=date.today().isoformat(),
                    user_id=user_id,
                )
                generated, used_gemini, _ = ai.generate_plan(goal_text.strip(), int(days), float(hours), priority)
                db.add_tasks(goal_id, generated, user_id=user_id)
                st.session_state["selected_goal_id"] = goal_id
                st.session_state["goal_selector"] = goal_id
                st.session_state["plan_notice"] = "Your tailored AI plan is ready." if used_gemini else "Sample plan ready. Add a Gemini key in Secrets for tailored AI plans."
            st.rerun()

    goals = db.get_goals(user_id)
    if goals:
        st.divider()
        st.subheader("Your goals")
        goal_options = {item["id"]: item["description"] for item in goals}
        selected_id = st.session_state.get("goal_selector", st.session_state.get("selected_goal_id"))
        if selected_id not in goal_options:
            selected_id = goals[0]["id"]
        selected_id = st.selectbox(
            "Choose a saved goal", list(goal_options), index=list(goal_options).index(selected_id),
            format_func=lambda goal_id: goal_options[goal_id][:55] + ("…" if len(goal_options[goal_id]) > 55 else ""),
            label_visibility="collapsed", key="goal_selector",
        )
        st.session_state["selected_goal_id"] = selected_id


goals = db.get_goals(user_id)
selected_id = st.session_state.get("selected_goal_id")
goal = db.get_goal(selected_id, user_id=user_id) if selected_id else None
if not goal:
    st.markdown('<div class="page-kicker">A calmer way to get things done</div>', unsafe_allow_html=True)
    st.markdown("""
    <section class="welcome-hero">
      <div class="hero-eyebrow">✦ YOUR PERSONAL PLANNING SPACE</div>
      <h1>Big goals. Smaller steps. Real progress.</h1>
      <div class="hero-copy">Tell us what you want to accomplish. Your planner will shape it into a practical day-by-day plan you can actually follow.</div>
      <div class="hero-tags"><span class="hero-tag">✧ Clear next steps</span><span class="hero-tag">◷ Realistic time blocks</span><span class="hero-tag">↗ Progress you can see</span></div>
    </section>
    <div class="empty-steps">
      <div class="empty-step"><div class="step-number">01 / SET YOUR GOAL</div><div class="step-title">Start with what matters</div><div class="step-copy">Choose a goal, a timeline, and the time you can make available.</div></div>
      <div class="empty-step"><div class="step-number">02 / GET A PLAN</div><div class="step-title">Turn it into daily actions</div><div class="step-copy">Get focused tasks with time estimates and clear priorities.</div></div>
      <div class="empty-step"><div class="step-number">03 / BUILD MOMENTUM</div><div class="step-title">Keep progress visible</div><div class="step-copy">Check off completed work and adjust the plan as you go.</div></div>
    </div>
    """, unsafe_allow_html=True)
    st.stop()

tasks = db.get_tasks(goal["id"], user_id=user_id)
today = date.today()
history = db.get_completion_history(goal["id"], user_id=user_id)
streak = current_streak(history, today)
completed_count = sum(bool(task["completed"]) for task in tasks)
pending_tasks = [task for task in tasks if not task["completed"]]
pending_count = len(pending_tasks)
progress = int(completed_count / len(tasks) * 100) if tasks else 0
capacity = max(1, int(goal["hours_per_day"] * 60))

if notice := st.session_state.pop("plan_notice", None):
    st.info(notice)

safe_goal = html.escape(goal["description"])
deadline_tag = f'<span class="hero-tag">⌁ Due {html.escape(goal["deadline"])}</span>' if goal.get("deadline") else ""
st.markdown('<div class="page-kicker">YOUR PLAN  /  AT A GLANCE</div>', unsafe_allow_html=True)
st.markdown(f"""
<section class="goal-hero"><div class="hero-flex"><div>
  <div class="hero-eyebrow">✦ A PLAN BUILT AROUND YOU</div>
  <h1>{safe_goal}</h1>
  <div class="hero-copy">One focused step at a time. Keep your momentum visible and your next move clear.</div>
  <div class="hero-tags"><span class="hero-tag">◷ {goal['days']} days</span><span class="hero-tag">◉ {goal['hours_per_day']:g} hr / day</span><span class="hero-tag">⚑ {html.escape(goal['priority'])} priority</span>{deadline_tag}</div>
</div><div class="ring-wrap"><div class="progress-ring" style="--progress:{progress * 3.6}deg"><div class="ring-center"><span class="ring-value">{progress}%</span><span style="font-size:.68rem">DONE</span></div></div><div class="ring-caption">Your momentum<br/>so far</div></div></div></section>
""", unsafe_allow_html=True)

total_duration = sum(task["estimated_minutes"] for task in tasks)
st.markdown(f"""
<div class="metric-grid">
  <div class="metric-card" style="--wash:#e8f8f3"><div class="metric-label">Planned tasks</div><div class="metric-value">{len(tasks)}</div><div class="metric-foot">{total_duration // 60}h {total_duration % 60}m of focused work</div></div>
  <div class="metric-card" style="--wash:#eaf0ff"><div class="metric-label">Completed</div><div class="metric-value">{completed_count}</div><div class="metric-foot">{progress}% of your plan finished</div></div>
  <div class="metric-card" style="--wash:#fff4df"><div class="metric-label">Still to do</div><div class="metric-value">{pending_count}</div><div class="metric-foot">Small steps add up</div></div>
  <div class="metric-card" style="--wash:#f4ecff"><div class="metric-label">Daily capacity</div><div class="metric-value">{goal['hours_per_day']:g}<span style="font-size:1rem;color:#7f8da0"> hr</span></div><div class="metric-foot">Available each day</div></div>
  <div class="metric-card" style="--wash:#fff0e8"><div class="metric-label">Current streak</div><div class="metric-value">🔥 {streak}</div><div class="metric-foot">Consecutive active days</div></div>
</div>
""", unsafe_allow_html=True)
st.progress(progress, text=f"Plan progress · {completed_count} of {len(tasks)} tasks complete")

overview_left, overview_right = st.columns([1.1, 0.9], gap="medium")
with overview_left:
    st.markdown('<div class="section-kicker">A GOOD PLACE TO START</div><div class="section-title">Your next focus</div>', unsafe_allow_html=True)
    if pending_tasks:
        next_task = min(pending_tasks, key=lambda task: (task.get("due_date") or "9999", task["day_number"], task["id"]))
        try:
            next_due = date.fromisoformat(str(next_task.get("due_date")))
            next_label = "OVERDUE" if next_due < today else ("DUE TODAY" if next_due == today else next_due.strftime("%b ") + str(next_due.day).upper())
        except ValueError:
            next_label = f"DAY {next_task['day_number']:02d}"
        priority_class = next_task["priority"].lower() if next_task["priority"] in {"High", "Medium", "Low"} else "medium"
        st.markdown(f"""
        <div class="overview-card"><div class="focus-eyebrow">NEXT UP · {html.escape(next_label)}</div>
        <div class="focus-title">{html.escape(next_task['description'])}</div>
        <div class="focus-meta"><span class="priority-pill priority-{priority_class}">{html.escape(next_task['priority'])} priority</span> &nbsp;·&nbsp; {next_task['estimated_minutes']} min</div></div>
        """, unsafe_allow_html=True)
    else:
        st.markdown('<div class="overview-card"><div class="focus-eyebrow">ALL CAUGHT UP</div><div class="focus-title">You completed every task in this plan.</div><div class="focus-meta">Take a moment to celebrate your progress.</div></div>', unsafe_allow_html=True)

with overview_right:
    st.markdown('<div class="section-kicker">PACE YOUR WORK</div><div class="section-title">Daily workload</div>', unsafe_allow_html=True)
    daily_load = {}
    for task in tasks:
        daily_load[task["day_number"]] = daily_load.get(task["day_number"], 0) + task["estimated_minutes"]
    if daily_load:
        max_days = max(daily_load.values()) or 1
        rows = []
        for day_number in sorted(daily_load)[:6]:
            minutes = daily_load[day_number]
            width = min(100, int(minutes / capacity * 100))
            rows.append(f'<div class="load-row"><span>Day {day_number}</span><div class="load-track"><div class="load-fill" style="width:{width}%"></div></div><span>{minutes}m</span></div>')
        extra = len(daily_load) - 6
        if extra > 0:
            rows.append(f'<div class="focus-meta">+ {extra} more days in your plan</div>')
        st.markdown(f'<div class="overview-card">{"".join(rows)}</div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="overview-card"><div class="focus-meta">No tasks yet. Regenerate your plan to add daily work.</div></div>', unsafe_allow_html=True)

st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
actions = st.columns([1.2, 1.15, 1.25])
with actions[0]:
    if st.button("↻  Refresh my plan", use_container_width=True, disabled=not goal):
        with st.spinner("Refreshing your plan…"):
            generated, used_gemini, _ = ai.generate_plan(goal["description"], goal["days"], goal["hours_per_day"], goal["priority"])
            db.delete_goal_tasks(goal["id"], user_id=user_id)
            db.add_tasks(goal["id"], generated, user_id=user_id)
        st.session_state["plan_notice"] = "Your plan has been refreshed." if used_gemini else "A sample plan was created. Add a Gemini key in Secrets for tailored AI plans."
        st.rerun()
with actions[1]:
    st.download_button(
        "⇩  Export CSV", data=export_csv(tasks), file_name=f"task-plan-{goal['id']}.csv",
        mime="text/csv", use_container_width=True,
    )
with actions[2]:
    st.download_button(
        "▤  Printable plan", data=printable_html(goal, tasks),
        file_name=f"task-plan-{goal['id']}.html", mime="text/html", use_container_width=True,
    )
st.caption("Open the printable HTML file and choose Print / Save as PDF.")

with st.expander("＋  Quick-add a task", expanded=False):
    with st.form(f"quick_add_form_{goal['id']}"):
        first_row = st.columns([2.5, 1.1])
        with first_row[0]:
            manual_description = st.text_input("Task", placeholder="e.g. Review chapter 3 notes")
        with first_row[1]:
            manual_date = st.date_input("Due date", value=today, key=f"quick_date_{goal['id']}")
        second_row = st.columns([1, 1, 1.2])
        with second_row[0]:
            manual_minutes = st.number_input("Minutes", min_value=5, max_value=1440, value=30, step=5)
        with second_row[1]:
            manual_priority = st.selectbox("Priority", ["High", "Medium", "Low"], key=f"quick_priority_{goal['id']}")
        with second_row[2]:
            add_manual_task = st.form_submit_button("Add task", type="primary", use_container_width=True)
    if add_manual_task:
        if not manual_description.strip():
            st.error("Enter a short task description first.")
        else:
            db.create_task(goal["id"], manual_description.strip(), manual_date.isoformat(),
                           int(manual_minutes), manual_priority, user_id=user_id)
            st.session_state["plan_notice"] = "Your task was added to the plan."
            st.rerun()

view = st.radio(
    "Choose a planner view", ["Today & overdue", "Full plan", "Calendar", "History"],
    horizontal=True, label_visibility="collapsed", key=f"planner_view_{goal['id']}",
)

if view == "Today & overdue":
    st.markdown('<div class="section-kicker">YOUR NEXT STEPS</div><div class="section-title">Today and overdue</div>', unsafe_allow_html=True)
    overdue_tasks = []
    due_today_tasks = []
    for task in tasks:
        try:
            due = date.fromisoformat(str(task.get("due_date")))
        except ValueError:
            continue
        if not task["completed"] and due < today:
            overdue_tasks.append(task)
        elif due == today:
            due_today_tasks.append(task)
    if not overdue_tasks and not due_today_tasks:
        st.success("You are clear for today. Enjoy the breathing room or get ahead with the full plan.")
    if overdue_tasks:
        st.markdown(f"**Overdue · {len(overdue_tasks)} task(s)**")
        st.caption("Move a task to today with one click, or complete it here.")
        for task in overdue_tasks:
            render_task(task, today, allow_reschedule=True)
    if due_today_tasks:
        st.markdown(f"**Due today · {len(due_today_tasks)} task(s)**")
        for task in due_today_tasks:
            render_task(task, today)

elif view == "Full plan":
    st.markdown('<div class="section-kicker">MAKE IT HAPPEN</div><div class="section-title">Your day-by-day plan</div>', unsafe_allow_html=True)
    if not tasks:
        st.warning("This goal does not have tasks yet. Refresh your plan to add them.")
    else:
        grouped = {}
        for task in tasks:
            grouped.setdefault(task.get("due_date") or "", []).append(task)
        for date_key, day_tasks in sorted(grouped.items()):
            try:
                task_date = date.fromisoformat(date_key)
                date_label = task_date.strftime("%A, %B ") + str(task_date.day)
                day_number = min(task["day_number"] for task in day_tasks)
            except ValueError:
                date_label, day_number = "Date not set", day_tasks[0]["day_number"]
            day_done = sum(bool(task["completed"]) for task in day_tasks)
            day_minutes = sum(task["estimated_minutes"] for task in day_tasks)
            with st.container(key=f"day_section_{date_key.replace('-', '_') or day_number}", border=True):
                st.markdown(f'<div class="day-header"><div><div class="day-title">Day {day_number:02d} · {html.escape(date_label)}</div><div class="day-subtitle">{day_minutes} min planned · {day_done}/{len(day_tasks)} complete</div></div><div class="day-count">{int(day_done / len(day_tasks) * 100)}% done</div></div>', unsafe_allow_html=True)
                for task in day_tasks:
                    render_task(task, today)

elif view == "Calendar":
    st.markdown('<div class="section-kicker">SEE THE SHAPE OF YOUR WEEK</div><div class="section-title">Calendar</div>', unsafe_allow_html=True)
    months = sorted({str(task.get("due_date") or today.isoformat())[:7] for task in tasks}) or [today.strftime("%Y-%m")]
    month_value = st.selectbox(
        "Month", months,
        format_func=lambda value: date.fromisoformat(value + "-01").strftime("%B %Y"),
        key=f"calendar_month_{goal['id']}",
    )
    year, month_number = map(int, month_value.split("-"))
    by_date = {}
    for task in tasks:
        by_date.setdefault(str(task.get("due_date") or ""), []).append(task)
    weekday_columns = st.columns(7)
    for column, weekday in zip(weekday_columns, calendar_lib.day_abbr):
        with column:
            st.caption(weekday)
    for week in calendar_lib.Calendar(firstweekday=0).monthdatescalendar(year, month_number):
        columns = st.columns(7)
        for column, calendar_day in zip(columns, week):
            with column:
                cell_tasks = by_date.get(calendar_day.isoformat(), []) if calendar_day.month == month_number else []
                cell_class = "calendar-cell" if calendar_day.month == month_number else "calendar-cell calendar-cell-muted"
                snippets = []
                for task in cell_tasks[:3]:
                    icon = "✓" if task["completed"] else "•"
                    snippets.append(f"{icon} {html.escape(task['description'][:24])}")
                more = f"<br/><small>+ {len(cell_tasks) - 3} more</small>" if len(cell_tasks) > 3 else ""
                cell_html = f"<div class='{cell_class}'><strong>{calendar_day.day}</strong><br/><small>{'<br/>'.join(snippets)}{more}</small></div>"
                st.markdown(cell_html, unsafe_allow_html=True)

else:
    st.markdown('<div class="section-kicker">MOMENTUM OVER TIME</div><div class="section-title">Completion history</div>', unsafe_allow_html=True)
    st.metric("Current daily streak", f"🔥 {streak} day(s)")
    daily_completions = {}
    for event in history:
        event_date = str(event["completed_at"])[:10]
        daily_completions[event_date] = daily_completions.get(event_date, 0) + 1
    chart_days = [today - timedelta(days=offset) for offset in reversed(range(14))]
    chart_data = [{"Date": day.strftime("%b ") + str(day.day), "Completed": daily_completions.get(day.isoformat(), 0)} for day in chart_days]
    st.bar_chart(chart_data, x="Date", y="Completed", height=210)
    if history:
        st.markdown("**Recent completed tasks**")
        for event in history[:30]:
            event_date = str(event["completed_at"])[:10]
            st.markdown(
                f"<div class='history-item'>✓ &nbsp; <strong>{html.escape(event_date)}</strong> &nbsp; {html.escape(event['task_description'])}</div>",
                unsafe_allow_html=True,
            )
        if len(history) > 30:
            st.caption(f"Showing the latest 30 of {len(history)} completion events.")
    else:
        st.info("Completed tasks will appear here, along with your daily streak.")

st.markdown('<div class="section-kicker">A HELPFUL NUDGE</div><div class="section-title">Your AI planning assistant</div>', unsafe_allow_html=True)
st.caption("Ask about your next step, priorities, or the tasks you still have open.")
if st.session_state.get("assistant_goal_id") != goal["id"]:
    st.session_state["chat_messages"] = []
    st.session_state["assistant_goal_id"] = goal["id"]
if "chat_messages" not in st.session_state:
    st.session_state["chat_messages"] = []
for message in st.session_state["chat_messages"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

quick_question = None
quick_cols = st.columns(3)
for col, prompt, key in zip(quick_cols, ["What should I do next?", "Which task matters most?", "How can I finish my pending tasks?"], ["quick_next", "quick_priority", "quick_pending"]):
    with col:
        if st.button(prompt, key=key, use_container_width=True):
            quick_question = prompt
question = st.chat_input("Ask anything about this plan…") or quick_question
if question:
    st.session_state["chat_messages"].append({"role": "user", "content": question})
    answer, _ = ai.answer_question(question, goal, db.get_tasks(goal["id"], user_id=user_id))
    st.session_state["chat_messages"].append({"role": "assistant", "content": answer})
    st.rerun()
