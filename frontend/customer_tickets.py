"""Durable customer support requests and their staff-reviewed responses."""
import db
import privacy
import verify

MAX_SUBJECT = 120
MAX_MESSAGE = 4000
MAX_REPLY = 4000


class TicketError(Exception):
    """A safe message for invalid or outdated ticket actions."""


def _text(value: str, label: str, maximum: int) -> str:
    value = (value or "").strip()
    if not value:
        raise TicketError(f"{label} is required.")
    if len(value) > maximum:
        raise TicketError(f"{label} must be {maximum} characters or fewer.")
    return value


def create(email: str, subject: str, message: str, order_id: str | None = None) -> int:
    subject = _text(subject, "Subject", MAX_SUBJECT)
    message = _text(message, "Message", MAX_MESSAGE)
    if order_id and not verify.find_order(order_id, email):
        raise TicketError("The selected order does not belong to this account.")
    email_hash = privacy.fingerprint(email)
    with db.connect() as conn:
        row = conn.execute(
            """INSERT INTO customer_tickets (customer_email_hash, order_id, subject, message)
               VALUES (%s, %s, %s, %s) RETURNING id""",
            (email_hash, order_id, subject, message)).fetchone()
        privacy.record(conn, email, order_id, "support_ticket_created")
    return int(row["id"])


def for_customer(email: str) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """SELECT id, order_id, subject, message, status, staff_reply, staff_note,
                      created_at, updated_at, reviewed_at
               FROM customer_tickets
               WHERE customer_email_hash = %s
               ORDER BY created_at DESC""",
            (privacy.fingerprint(email),)).fetchall()


def pending() -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """SELECT t.id, t.order_id, t.subject, t.message, t.status, t.created_at,
                      a.customer_name
               FROM customer_tickets t
               LEFT JOIN accounts a ON a.email_hash = t.customer_email_hash
               WHERE t.status = 'pending_approval'
               ORDER BY t.created_at""").fetchall()


def history(limit: int = 50, offset: int = 0) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """SELECT t.id, t.order_id, t.subject, t.message, t.status, t.staff_reply, t.staff_note,
                      t.created_at, t.reviewed_at, a.customer_name
               FROM customer_tickets t
               LEFT JOIN accounts a ON a.email_hash = t.customer_email_hash
               ORDER BY t.created_at DESC
               LIMIT %s OFFSET %s""", (limit, offset)).fetchall()


def history_count() -> int:
    with db.connect() as conn:
        return int(conn.execute("SELECT count(*) AS total FROM customer_tickets").fetchone()["total"])


def review(ticket_id: int, staff_email: str, status: str, reply: str, note: str = "") -> None:
    if status not in ("answered", "escalated"):
        raise TicketError("Choose a valid ticket outcome.")
    reply = _text(reply, "Reply to customer", MAX_REPLY)
    note = (note or "").strip()
    if len(note) > MAX_REPLY:
        raise TicketError(f"Staff note must be {MAX_REPLY} characters or fewer.")
    with db.connect() as conn:
        changed = conn.execute(
            """UPDATE customer_tickets
               SET status = %s, staff_reply = %s, staff_note = %s,
                   reviewed_by_hash = %s, updated_at = now(), reviewed_at = now()
               WHERE id = %s AND status = 'pending_approval'""",
            (status, reply, note or None, privacy.fingerprint(staff_email), ticket_id)).rowcount
        if not changed:
            raise TicketError("This ticket has already been reviewed. Refresh the queue.")
        customer = conn.execute(
            "SELECT customer_email_hash, order_id FROM customer_tickets WHERE id = %s",
            (ticket_id,)).fetchone()
        conn.execute(
            """INSERT INTO access_log (email_hash, order_id, event)
               VALUES (%s, %s, %s)""",
            (customer["customer_email_hash"], customer["order_id"], f"support_ticket_{status}"))
