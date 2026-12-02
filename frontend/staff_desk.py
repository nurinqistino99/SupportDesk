"""Staff ticket-processing page shared by the standalone app and authenticated staff route."""
import json
from pathlib import Path

import streamlit as st

import accounts
import customer_tickets
import gmail_tool
import graph as support
import staff_work
import tools
import tracing

HERE = Path(__file__).resolve().parent


@st.cache_resource
def get_graph():
    return support.build_graph()


def _set_action(action: str, thread_id: str | None = None) -> None:
    st.session_state.staff_action = action
    st.session_state.staff_thread = thread_id


def _refresh_work_status(graph, thread_id: str) -> None:
    values = support.case_state(graph, thread_id)
    if support.pending_review(graph, thread_id):
        staff_work.set_status(thread_id, "pending_approval")
    elif values.get("decision") is not None:
        staff_work.set_status(thread_id, "completed", values["decision"])


def _run_action(graph) -> None:
    action = st.session_state.pop("staff_action", None)
    if not action:
        return

    thread_id = st.session_state.pop("staff_thread", None)
    if action == "run":
        thread_id = support.new_thread_id()
        staff_work.create_case(thread_id)
        st.session_state.active_thread_id = thread_id
        stream = support.start_case(
            tracing.trace_case(graph, thread_id), thread_id,
            st.session_state.ticket_text, st.session_state.ticket_email)
    elif action in ("approve", "reject") and thread_id:
        original = (support.pending_review(graph, thread_id) or {}).get("draft", "")
        edited = st.session_state.get(f"edit_{thread_id}", original)
        answer = {
            "action": "reject" if action == "reject" else ("edit" if edited.strip() != original.strip() else "approve"),
            "text": edited,
            "note": st.session_state.get(f"note_{thread_id}", ""),
        }
        stream = support.resume_case(
            tracing.trace_case(graph, thread_id, "support-ticket-after-review"), thread_id, answer)
    else:
        return

    with st.status("Agent is running..." if action == "run" else "Finishing the case...", expanded=True) as status:
        try:
            for update in stream:
                for node, changes in update.items():
                    if node != "__interrupt__":
                        status.write(f"**{support.NODE_TITLES[node]}**: {' '.join(changes.get('log', []))}")
        except gmail_tool.MailError as error:
            if thread_id:
                staff_work.set_status(thread_id, "failed")
            st.error(f"NOT SENT: {error}")
            status.update(label="Not sent", state="error", expanded=True)
            return
        status.update(label="Agent step finished", state="complete", expanded=False)

    if thread_id:
        _refresh_work_status(graph, thread_id)


def _logout() -> None:
    state = st.session_state
    accounts.end_session(state.get("login"))
    for key in ("email", "login", "role", "active_thread_id", "staff_action", "staff_thread",
                "ticket_text", "ticket_email", "sample_idx"):
        state.pop(key, None)
    for key in list(state):
        if key.startswith(("edit_", "note_")):
            state.pop(key, None)


def render() -> None:
    st.title("Customer ticket support desk")
    st.write("Agent-assisted ticket replies with human review for cases that need approval.")
    if st.button("Log out", on_click=_logout):
        st.switch_page("order_app.py")

    graph = get_graph()
    if "ticket_text" not in st.session_state:
        samples = json.loads((HERE / "data" / "sample_tickets.json").read_text(encoding="utf-8"))
        st.session_state.sample_idx = 0
        st.session_state.ticket_text = samples[0]["text"]
        st.session_state.ticket_email = samples[0]["email"]
    else:
        samples = json.loads((HERE / "data" / "sample_tickets.json").read_text(encoding="utf-8"))

    _run_action(graph)
    new_tab, pending_tab, history_tab, dashboard_tab = st.tabs(
        ["New case", "Pending approval", "Ticket history", "Work dashboard"])

    with new_tab:
        st.selectbox("Sample tickets", range(len(samples)),
                     format_func=lambda index: samples[index]["title"], key="sample_idx",
                     on_change=lambda: _load_sample(samples))
        st.text_area("Customer ticket", key="ticket_text", height=180)
        st.text_input("Customer email", key="ticket_email")
        st.button("Run the agent", type="primary", on_click=_set_action, args=("run",), width="stretch")

        thread_id = st.session_state.get("active_thread_id")
        if not thread_id:
            st.caption("Choose a ticket and run the agent to start a case.")
        else:
            values = support.case_state(graph, thread_id)
            review = support.pending_review(graph, thread_id)
            if values.get("category"):
                columns = st.columns(4)
                columns[0].metric("Category", values["category"].replace("_", " "))
                columns[1].metric("Urgency", values["urgency"])
                columns[2].metric("Sentiment", values["sentiment"])
                columns[3].metric("Refund asked", "yes" if values.get("refund_requested") else "no")
                st.caption(f"The customer wants: {values['summary']}")
            if "order" in values:
                st.info(tools.describe_order(values["order"]))
            if values.get("policy"):
                with st.expander("Policy text the agent was allowed to use"):
                    st.text(values["policy"])
            if review:
                st.warning("A human agent must decide. " + " | ".join(review["reasons"]))
                st.text_area("Draft reply (edit if needed)", value=review["draft"],
                             key=f"edit_{thread_id}", height=240)
                st.text_input("Note (used when rejecting)", key=f"note_{thread_id}")
                approve, reject, _ = st.columns([1, 2, 3])
                approve.button("Approve and send", type="primary", on_click=_set_action,
                               args=("approve", thread_id), width="stretch")
                reject.button("Reject and escalate", on_click=_set_action,
                              args=("reject", thread_id), width="stretch")
            elif values.get("decision") is not None:
                if values["decision"] == "rejected":
                    st.error("Escalated to a team lead. No reply was sent.")
                else:
                    labels = {"auto": "Sent automatically.", "approved": "Sent after approval.",
                              "edited": "Sent after editing."}
                    st.success(labels[values["decision"]])
                    st.info(values.get("delivery", ""))
                    st.text_area("Reply that was sent", value=values.get("final_reply", ""), disabled=True)
            if values.get("log"):
                with st.expander("Agent log"):
                    for line in values["log"]:
                        st.write("- " + line)

    with pending_tab:
        st.subheader("Customer requests")
        customer_queue = customer_tickets.pending()
        if not customer_queue:
            st.info("No customer requests are waiting for review.")
        else:
            selected_ticket = st.selectbox(
                "Waiting customer requests",
                [int(ticket["id"]) for ticket in customer_queue],
                format_func=lambda ticket_id: _customer_ticket_label(ticket_id, customer_queue),
                key="selected_customer_ticket")
            ticket = next(item for item in customer_queue if int(item["id"]) == selected_ticket)
            st.caption(
                f"Customer: {ticket['customer_name'] or 'Account unavailable'}"
                + (f" · Order: {ticket['order_id']}" if ticket["order_id"] else "")
                + f" · Submitted: {ticket['created_at'].astimezone().strftime('%Y-%m-%d %H:%M')}")
            with st.container(border=True):
                st.markdown("**Customer request**")
                st.text(ticket["message"])
                with st.form(f"customer_ticket_review_{selected_ticket}", clear_on_submit=False):
                    reply = st.text_area("Reply shown in the customer's ticket history", max_chars=customer_tickets.MAX_REPLY,
                                         height=180)
                    note = st.text_input("Internal staff note (optional)", max_chars=customer_tickets.MAX_REPLY)
                    approve_ticket, escalate_ticket = st.columns(2)
                    approve = approve_ticket.form_submit_button("Approve and reply", type="primary", width="stretch")
                    escalate = escalate_ticket.form_submit_button("Escalate and reply", width="stretch")
                if approve or escalate:
                    try:
                        customer_tickets.review(
                            selected_ticket, st.session_state.email,
                            "answered" if approve else "escalated", reply, note)
                    except customer_tickets.TicketError as error:
                        st.error(str(error))
                    else:
                        st.success("The ticket decision and reply were saved.")
                        st.rerun()

        st.divider()
        st.subheader("Agent reviews")
        records = staff_work.pending_cases()
        if not records:
            st.info("No agent-generated cases are waiting for approval.")
        else:
            threads = [record["thread_id"] for record in records]
            selected = st.selectbox(
                "Cases waiting for approval",
                threads,
                format_func=lambda thread: _pending_label(graph, thread, records))
            values = support.case_state(graph, selected)
            review = support.pending_review(graph, selected)
            if not values:
                st.error("This case is no longer available in the agent process. Start a new case.")
                staff_work.set_status(selected, "failed")
            elif review:
                st.write(values.get("ticket", ""))
                st.caption(f"Customer e-mail: {values.get('customer_email', '')}")
                st.warning(" | ".join(review["reasons"]))
                st.text_area("Draft reply", value=review["draft"], key=f"edit_{selected}", height=240)
                st.text_input("Note (used when rejecting)", key=f"note_{selected}")
                approve, reject = st.columns(2)
                approve.button("Approve and send", type="primary", on_click=_set_action,
                               args=("approve", selected), width="stretch")
                reject.button("Reject and escalate", on_click=_set_action,
                              args=("reject", selected), width="stretch")
            else:
                st.error("This case is not waiting for approval anymore.")

    with history_tab:
        st.subheader("Customer ticket history")
        total_tickets = customer_tickets.history_count()
        if not total_tickets:
            st.info("No customer tickets have been submitted.")
        else:
            page_size = 50
            page_count = (total_tickets + page_size - 1) // page_size
            if st.session_state.get("staff_ticket_history_page", 1) > page_count:
                st.session_state.staff_ticket_history_page = page_count
            page = st.selectbox("History page", range(1, page_count + 1), key="staff_ticket_history_page")
            start = (page - 1) * page_size
            records = customer_tickets.history(page_size, start)
            st.caption(f"Showing {start + 1}-{start + len(records)} of {total_tickets} tickets.")
            for ticket in records:
                status = {
                    "pending_approval": "Pending review",
                    "answered": "Answered",
                    "escalated": "Escalated",
                }[ticket["status"]]
                submitted = ticket["created_at"].astimezone().strftime("%Y-%m-%d %H:%M")
                label = f"#{ticket['id']} · {status} · {ticket['subject']} · {submitted}"
                with st.expander(label):
                    st.caption(
                        f"Customer: {ticket['customer_name'] or 'Account deleted'}"
                        + (f" · Order: {ticket['order_id']}" if ticket["order_id"] else ""))
                    st.markdown("**Customer request**")
                    st.text(ticket["message"])
                    if ticket["staff_reply"]:
                        st.markdown("**Staff reply**")
                        st.text(ticket["staff_reply"])
                    if ticket["staff_note"]:
                        st.markdown("**Internal note**")
                        st.text(ticket["staff_note"])
                    if ticket["reviewed_at"]:
                        st.caption(f"Reviewed: {ticket['reviewed_at'].astimezone().strftime('%Y-%m-%d %H:%M')}")

    with dashboard_tab:
        totals = staff_work.dashboard()
        st.caption("Counts include agent cases and customer tickets. Completed includes approved replies and escalations. Week = today and the previous 6 days.")
        columns = st.columns(5)
        columns[0].metric("Completed — last 7 days", totals["completed_week"])
        columns[1].metric("Completed — yesterday", totals["completed_yesterday"])
        columns[2].metric("Completed — today", totals["completed_today"])
        columns[3].metric("Pending approval now", totals["pending_total"])
        columns[4].metric("Pending created today", totals["pending_today"])


def _load_sample(samples: list[dict]) -> None:
    sample = samples[st.session_state.sample_idx]
    st.session_state.ticket_text = sample["text"]
    st.session_state.ticket_email = sample["email"]


def _pending_label(graph, thread_id: str, records: list[dict]) -> str:
    record = next(item for item in records if item["thread_id"] == thread_id)
    values = support.case_state(graph, thread_id)
    created = record["created_at"].astimezone().strftime("%Y-%m-%d %H:%M")
    summary = values.get("summary") or values.get("ticket", "Case unavailable")
    return f"{created} | {summary[:70]}"


def _customer_ticket_label(ticket_id: int, records: list[dict]) -> str:
    ticket = next(item for item in records if int(item["id"]) == ticket_id)
    created = ticket["created_at"].astimezone().strftime("%Y-%m-%d %H:%M")
    customer = ticket["customer_name"] or "Customer"
    return f"#{ticket_id} · {customer} · {ticket['subject']} · {created}"
