"""Persistence for staff case status and dashboard counts."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import db

KUALA_LUMPUR = ZoneInfo("Asia/Kuala_Lumpur")


def create_case(thread_id: str) -> None:
    with db.connect() as conn:
        conn.execute("INSERT INTO staff_work (thread_id, status) VALUES (%s, 'processing')", (thread_id,))


def set_status(thread_id: str, status: str, decision: str | None = None) -> None:
    completed = status == "completed"
    with db.connect() as conn:
        changed = conn.execute(
            """UPDATE staff_work
               SET status = %s, decision = %s, updated_at = now(),
                   completed_at = CASE WHEN %s THEN now() ELSE NULL END
               WHERE thread_id = %s""",
            (status, decision, completed, thread_id)).rowcount
    if not changed:
        raise RuntimeError(f"No staff work record exists for thread {thread_id}.")


def pending_cases() -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """SELECT thread_id, created_at FROM staff_work
               WHERE status = 'pending_approval' ORDER BY created_at""").fetchall()


def dashboard() -> dict[str, int]:
    today = datetime.now(KUALA_LUMPUR).date()
    start_today = datetime.combine(today, time.min, tzinfo=KUALA_LUMPUR)
    start_yesterday = start_today - timedelta(days=1)
    start_week = start_today - timedelta(days=6)
    with db.connect() as conn:
        work = conn.execute(
            """SELECT
                 count(*) FILTER (WHERE status = 'completed' AND completed_at >= %s) AS completed_week,
                 count(*) FILTER (WHERE status = 'completed'
                                  AND completed_at >= %s AND completed_at < %s) AS completed_yesterday,
                 count(*) FILTER (WHERE status = 'completed' AND completed_at >= %s) AS completed_today,
                 count(*) FILTER (WHERE status = 'pending_approval') AS pending_total,
                 count(*) FILTER (WHERE status = 'pending_approval' AND created_at >= %s) AS pending_today
               FROM staff_work""",
            (start_week, start_yesterday, start_today, start_today, start_today)).fetchone()
        tickets = conn.execute(
            """SELECT
                 count(*) FILTER (WHERE status IN ('answered', 'escalated') AND reviewed_at >= %s) AS completed_week,
                 count(*) FILTER (WHERE status IN ('answered', 'escalated')
                                  AND reviewed_at >= %s AND reviewed_at < %s) AS completed_yesterday,
                 count(*) FILTER (WHERE status IN ('answered', 'escalated') AND reviewed_at >= %s) AS completed_today,
                 count(*) FILTER (WHERE status = 'pending_approval') AS pending_total,
                 count(*) FILTER (WHERE status = 'pending_approval' AND created_at >= %s) AS pending_today
               FROM customer_tickets""",
            (start_week, start_yesterday, start_today, start_today, start_today)).fetchone()
    return {key: int(work[key]) + int(tickets[key]) for key in work}
