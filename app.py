"""Streamlit interface for the Mini AI Task Planner."""

from datetime import date
from pathlib import Path
import sys

import streamlit as st

# Support both `streamlit run task_planner/app.py` and running from this folder.
sys.path.insert(0, str(Path(__file__).parent))
import ai
import database as db


st.set_page_config(page_title="Mini AI Task Planner", page_icon="✅", layout="wide")
db.initialize_database()

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1150px;}
    [data-testid="stMetric"] {background: #f5f7fb; padding: 14px 16px; border-radius: 12px;}
    .day-heading {font-size: 1.1rem; font-weight: 700; margin: 0.2rem 0 0.8rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.title("✅ Mini Planner")
    st.caption("Turn a goal into a plan you can follow.")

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
        submitted = st.form_submit_button("Generate my plan", type="primary", use_container_width=True)

    if submitted:
        if not goal_text.strip():
            st.error("Describe your goal before generating a plan.")
        else:
            with st.spinner("Planning your tasks…"):
                goal_id = db.create_goal(
                    goal_text.strip(), int(days), float(hours), priority,
                    deadline.isoformat() if deadline else None,
                )
                tasks, used_gemini, fallback_reason = ai.generate_plan(
                    goal_text.strip(), int(days), float(hours), priority
                )
                db.add_tasks(goal_id, tasks)
                st.session_state["selected_goal_id"] = goal_id
                st.session_state["goal_selector"] = goal_id
                if used_gemini:
                    st.success("Your AI plan is ready.")
                else:
                    st.info("A sample plan is ready. Add a Gemini API key to generate a tailored AI plan.")
            st.rerun()

    goals = db.get_goals()
    if goals:
        st.divider()
        st.subheader("Your goals")
        goal_options = {goal["id"]: goal["description"] for goal in goals}
        selected_id = st.session_state.get("goal_selector", st.session_state.get("selected_goal_id"))
        if selected_id not in goal_options:
            selected_id = goals[0]["id"]
        selected_id = st.selectbox(
            "Choose a saved goal",
            list(goal_options),
            index=list(goal_options).index(selected_id),
            format_func=lambda goal_id: goal_options[goal_id][:55] + ("…" if len(goal_options[goal_id]) > 55 else ""),
            label_visibility="collapsed",
            key="goal_selector",
        )
        st.session_state["selected_goal_id"] = selected_id

st.title("Your task dashboard")
goals = db.get_goals()
selected_id = st.session_state.get("selected_goal_id")
goal = db.get_goal(selected_id) if selected_id else None

if not goal:
    st.info("Create your first goal in the sidebar to see a task plan here.")
    st.stop()

tasks = db.get_tasks(goal["id"])
completed_count = sum(bool(task["completed"]) for task in tasks)
pending_count = len(tasks) - completed_count
progress = int(completed_count / len(tasks) * 100) if tasks else 0

st.markdown(f"### {goal['description']}")
deadline_note = f" · Deadline: {goal['deadline']}" if goal.get("deadline") else ""
st.caption(f"{goal['days']} days · {goal['hours_per_day']:g} hours per day · {goal['priority']} priority{deadline_note}")

metric_cols = st.columns(4)
metric_cols[0].metric("Total tasks", len(tasks))
metric_cols[1].metric("Completed", completed_count)
metric_cols[2].metric("Pending", pending_count)
metric_cols[3].metric("Progress", f"{progress}%")
st.progress(progress, text=f"{progress}% complete")

top_cols = st.columns([1, 3])
with top_cols[0]:
    if st.button("↻ Regenerate plan", use_container_width=True, disabled=not goal):
        with st.spinner("Making a fresh plan…"):
            new_tasks, used_gemini, _ = ai.generate_plan(
                goal["description"], goal["days"], goal["hours_per_day"], goal["priority"]
            )
            db.delete_goal_tasks(goal["id"])
            db.add_tasks(goal["id"], new_tasks)
        st.session_state["selected_goal_id"] = goal["id"]
        if not used_gemini:
            st.toast("A sample plan was created. Check your API key to use Gemini.")
        st.rerun()

st.subheader("Daily plan")
if not tasks:
    st.warning("This goal does not have any tasks yet. Regenerate the plan to add them.")
else:
    grouped: dict[int, list[dict]] = {}
    for task in tasks:
        grouped.setdefault(task["day_number"], []).append(task)

    for day_number in sorted(grouped):
        day_tasks = grouped[day_number]
        total_minutes = sum(task["estimated_minutes"] for task in day_tasks)
        with st.container(border=True):
            st.markdown(f'<div class="day-heading">Day {day_number} <span style="color:#738094;font-weight:400">· {total_minutes} min</span></div>', unsafe_allow_html=True)
            for task in day_tasks:
                col_check, col_text, col_priority = st.columns([0.5, 5, 1.1])
                with col_check:
                    checked = st.checkbox(
                        "Completed", value=bool(task["completed"]), key=f"complete_{task['id']}",
                        label_visibility="collapsed",
                    )
                    if checked != bool(task["completed"]):
                        db.set_task_completed(task["id"], checked)
                with col_text:
                    title = f"~~{task['description']}~~" if task["completed"] else task["description"]
                    st.markdown(title)
                    st.caption(f"{task['estimated_minutes']} min")
                with col_priority:
                    st.markdown(f"**{task['priority']}**")

                with st.expander("Edit or delete this task"):
                    edit_key = f"edit_{task['id']}"
                    edited = st.text_input("Task description", value=task["description"], key=edit_key)
                    edit_col, delete_col = st.columns(2)
                    with edit_col:
                        if st.button("Save description", key=f"save_{task['id']}", disabled=not edited.strip()):
                            db.update_task_description(task["id"], edited.strip())
                            st.rerun()
                    with delete_col:
                        if st.button("Delete task", key=f"delete_{task['id']}", type="secondary"):
                            db.delete_task(task["id"])
                            st.rerun()

st.divider()
st.subheader("Ask your AI assistant")
st.caption("Answers use the saved tasks and their completion status.")
if "chat_messages" not in st.session_state:
    st.session_state["chat_messages"] = []
for message in st.session_state["chat_messages"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

question = st.chat_input("Try ‘What should I do today?’")
if question:
    st.session_state["chat_messages"].append({"role": "user", "content": question})
    answer, used_gemini = ai.answer_question(question, goal, db.get_tasks(goal["id"]))
    st.session_state["chat_messages"].append({"role": "assistant", "content": answer})
    st.rerun()
