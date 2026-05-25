import streamlit as st
import os, json, hashlib
from datetime import datetime, timedelta
from openai import OpenAI
from tzlocal import get_localzone

DB_FILE = "schedule.json"

def hash_password(password):
    return hashlib.sha256(str.encode(password)).hexdigest()

def load_db():
    if not os.path.exists(DB_FILE): return {}
    try:
        with open(DB_FILE, "r") as f:
            content = f.read().strip()
            return json.loads(content) if content else {}
    except:
        return {}

def save_db(db):
    with open(DB_FILE, "w") as f:
        json.dump(db, f, indent=4)

def format_schedule(schedule_json):
    lines = []

    for day in schedule_json.get("days", []):
        date_obj = datetime.strptime(day["date"], "%Y-%m-%d")
        short_date = f"{date_obj.month}/{date_obj.day}"
        lines.append(f"{day['day']} - {short_date}:")

        tasks = day.get("tasks", [])

        if tasks:
            for task in tasks:
                time_str = ""
                if "start" in task:
                    start = datetime.strptime(task["start"], "%H:%M").strftime("%I:%M %p")
                    if "end" in task:
                        end = datetime.strptime(task["end"], "%H:%M").strftime("%I:%M %p")
                        time_str = f"{start} - {end}: "
                    else:
                        time_str = f"{start}: "

                lines.append(f"    {time_str}{task['title']}")

                if "notes" in task:
                    lines.append(f"        Notes: {task['notes']}")
                if "location" in task:
                    lines.append(f"        Location: {task['location']}")
                if "repeat" in task and isinstance(task["repeat"], dict):
                    r = task["repeat"]
                    if r.get("type") and r.get("type") != "none":
                        lines.append(f"        Repeat: {r}")

            lines.append("")

        busy = day.get("busy", "none")
        lines.append(f"    Busy: {busy}")

        sleep = day.get("sleep", {})
        if isinstance(sleep, dict) and "start" in sleep and "end" in sleep:
            start = datetime.strptime(sleep["start"], "%H:%M").strftime("%I:%M %p")
            end = datetime.strptime(sleep["end"], "%H:%M").strftime("%I:%M %p")
            lines.append(f"    Sleep: {start} - {end}")
        else:
            lines.append("    Sleep: none")

    return "\n".join(lines)

def create_ics(schedule_json):
    local_tz_name = str(get_localzone())
    ics_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Scheduler//EN",
        "CALSCALE:GREGORIAN"
    ]
    for day in schedule_json.get("days", []):
        date = datetime.strptime(day["date"], "%Y-%m-%d")
        for task in day.get("tasks", []):
            if "start" not in task:
                continue
            start_dt = datetime.combine(date, datetime.strptime(task["start"], "%H:%M").time())
            if "end" in task:
                end_dt = datetime.combine(date, datetime.strptime(task["end"], "%H:%M").time())
            else:
                end_dt = start_dt + timedelta(hours=1)
            ics_lines.append("BEGIN:VEVENT")
            ics_lines.append(f"SUMMARY:{task['title']}")
            ics_lines.append(f"DTSTART;TZID={local_tz_name}:{start_dt.strftime('%Y%m%dT%H%M%S')}")
            ics_lines.append(f"DTEND;TZID={local_tz_name}:{end_dt.strftime('%Y%m%dT%H%M%S')}")
            if "location" in task:
                ics_lines.append(f"LOCATION:{task['location']}")
            if "notes" in task:
                ics_lines.append(f"DESCRIPTION:{task['notes']}")
            r = task.get("repeat")
            if isinstance(r, dict):
                if r.get("type") == "daily":
                    ics_lines.append(f"RRULE:FREQ=DAILY;INTERVAL={r.get('interval',1)}")
                elif r.get("type") == "weekly":
                    days_map = {
                        "Monday":"MO","Tuesday":"TU","Wednesday":"WE",
                        "Thursday":"TH","Friday":"FR","Saturday":"SA","Sunday":"SU"
                    }
                    byday = ",".join(days_map[d] for d in r.get("days", []))
                    ics_lines.append(f"RRULE:FREQ=WEEKLY;BYDAY={byday}")
                elif r.get("type") == "custom":
                    parts = []
                    if "interval" in r:
                        parts.append(f"INTERVAL={r['interval']}")
                    if "days" in r:
                        days_map = {
                            "Monday":"MO","Tuesday":"TU","Wednesday":"WE",
                            "Thursday":"TH","Friday":"FR","Saturday":"SA","Sunday":"SU"
                        }
                        parts.append("BYDAY=" + ",".join(days_map[d] for d in r["days"]))
                    if "until" in r:
                        until_dt = datetime.strptime(r["until"], "%Y-%m-%d")
                        parts.append("UNTIL=" + until_dt.strftime("%Y%m%dT000000Z"))
                    ics_lines.append("RRULE:FREQ=WEEKLY;" + ";".join(parts))
            ics_lines.append("END:VEVENT")
    ics_lines.append("END:VCALENDAR")
    return "\n".join(ics_lines)

if "logged_in_user" not in st.session_state:
    st.title("🔐 AI Scheduler Login")
    tab1, tab2 = st.tabs(["Login", "Create Account"])
    with tab1:
        u = st.text_input("Username", key="l_u")
        p = st.text_input("Password", type="password", key="l_p")
        if st.button("Login"):
            db = load_db()
            if u in db and db[u]["password"] == hash_password(p):
                st.session_state.logged_in_user = u
                st.session_state.busy_input = db[u].get("busy", "")
                st.session_state.sleep_input = db[u].get("sleep", "")
                st.session_state.convo = db[u].get("convo", [])
                st.rerun()
            else:
                st.error("Invalid credentials")
    with tab2:
        new_u = st.text_input("New Username", key="s_u")
        new_p = st.text_input("New Password", type="password", key="s_p")
        if st.button("Sign Up"):
            db = load_db()
            if new_u in db:
                st.error("User exists")
            else:
                db[new_u] = {"password": hash_password(new_p), "busy": "", "sleep": "", "convo": []}
                save_db(db)
                st.success("Account created!")
    st.stop()

current_user = st.session_state.logged_in_user

def sync_data():
    db = load_db()
    db[current_user]["convo"] = st.session_state.convo
    db[current_user]["busy"] = st.session_state.busy_input
    db[current_user]["sleep"] = st.session_state.sleep_input
    save_db(db)

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def system_prompt(unavailable_times, sleep_times):
    return f"""
You are a scheduling assistant. Your ONLY job is to generate and update a one-week schedule.

Current time and date: {datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")}

Return ONLY valid JSON.

{{
  "days": [
    {{
      "day": "Monday",
      "date": "2026-05-03",
      "tasks": [
        {{
          "title": "Task name",
          "start": "15:00",
          "end": "16:00",
          "location": "Gym",
          "notes": "optional",
          "repeat": {{
            "type": "daily",
            "interval": 1
          }}
        }}
      ],
      "busy": "{unavailable_times if unavailable_times else "none"}",
      "sleep": {{
        "start": "23:00",
        "end": "07:00"
      }}
    }}
  ]
}}
"""

def call_model():
    response = client.chat.completions.create(
        model="gpt-4o",
        response_format={"type": "json_object"},
        messages=st.session_state["convo"]
    )
    return json.loads(response.choices[0].message.content)

def update_system_prompt():
    new_prompt = system_prompt(st.session_state.busy_input, st.session_state.sleep_input)
    for m in st.session_state["convo"]:
        if m["role"] == "system":
            m["content"] = new_prompt
    st.session_state["convo"].append({"role": "user", "content": "Update schedule"})
    with st.spinner("Updating..."):
        res = call_model()
    st.session_state["convo"].append({"role": "assistant", "content": json.dumps(res)})
    sync_data()
    st.rerun()

with st.sidebar:
    st.title("⚙️ Settings")
    st.write(f"User: **{current_user}**")
    st.text_area("Busy Hours", key="busy_input", on_change=update_system_prompt)
    st.text_input("Sleep Hours", key="sleep_input", on_change=update_system_prompt)

    assistant_msgs = [m["content"] for m in st.session_state.get("convo", []) if m["role"] == "assistant"]
    if assistant_msgs:
        schedule_json = json.loads(assistant_msgs[-1])
        ics_content = create_ics(schedule_json)
        st.download_button("📅 Export", data=ics_content, file_name="schedule.ics")

    if st.button("Clear Chat"):
        st.session_state["convo"] = [{"role": "system", "content": system_prompt(st.session_state.busy_input, st.session_state.sleep_input)}]
        sync_data()
        st.rerun()

    if st.button("Logout"):
        sync_data()
        del st.session_state.logged_in_user
        st.rerun()

if "convo" not in st.session_state or not st.session_state["convo"]:
    st.session_state["convo"] = [{"role": "system", "content": system_prompt(st.session_state.busy_input, st.session_state.sleep_input)}]

st.title("✨ AI Scheduler")

with st.form("input", clear_on_submit=True):
    user_input = st.text_input("Add to your schedule...")
    submitted = st.form_submit_button("Submit")
    if submitted and user_input:
        st.session_state["convo"].append({"role": "user", "content": user_input})
        with st.spinner("Updating..."):
            res = call_model()
        st.session_state["convo"].append({"role": "assistant", "content": json.dumps(res)})
        sync_data()
        st.rerun()

assistant_msgs = [m["content"] for m in st.session_state.get("convo", []) if m["role"] == "assistant"]
if assistant_msgs:
    schedule_json = json.loads(assistant_msgs[-1])
    formatted = format_schedule(schedule_json)
    st.markdown(f"```\n{formatted}\n```")