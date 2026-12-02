"""STEP 8: order_app.py - the customer's chat. The customer has an account. The privacy notice is the first thing in the chat.

   notice (choose: with AI / without AI) -> log in, create an account (e-mail confirmed by a code) or forgot password
   -> order number -> order status and questions. An order is shown only if it belongs to the e-mail address of the account.

   streamlit run order_app.py --server.port 8614 --server.address 127.0.0.1
   (with .streamlit/config.toml in place the page opens on https://127.0.0.1:8614)   [SLAID-7]
"""
import json
import re
import secrets
import time

import psycopg
import streamlit as st

import accounts
import chat
import customer_tickets
import db
import privacy
import tools
import verify

# the words on the screen, in both languages (section 7(3): notice and choice in the national and English languages)
WORDS = {
    "en": {"title": "Check your order", "read": "Privacy notice", "choose": "First choose one of the buttons above",
           "agree": "Agree and chat with AI", "without": "Continue without AI", "end": "End chat",
           "ask_order": "What is your order number? For example RG-1003.",
           "bad_order": "I did not find an order number. Type it as written, for example RG-1003.",
           "ask_email": "What is the e-mail address on that order?",
           "bad_email": "That is not an e-mail address. Please type it again.",
           "sent": "If these details match an order, a 6-digit code is on its way to that e-mail address. Type the code. "
                   "Type NEW to start with other details.",
           "bad_code": "Type the 6-digit code, or NEW to start with other details.",
           "verified": "Verified. Here is your order:", "ask_ai": "You can now ask about this order.",
           "no_ai": "The AI chat is off, so here is your order from our records:",
           "turn_on": "Turn on the AI chat", "withdraw": "Withdraw my consent", "withdrawn": "Consent withdrawn. The AI chat is off.",
           "turned_on": "The AI chat is on. Ask about this order.", "download": "Download my data",
           "hint_order": "Order number", "hint_email": "E-mail address", "hint_code": "6-digit code",
           "hint_ask": "Ask about this order",
           "login": "Log in", "signup": "Create account", "password": "Password", "password2": "Repeat the password",
           "full_name": "Full name",
           "pw_rules": "At least 8 characters, including an uppercase letter, a lowercase letter, and a symbol.",
           "pw_mismatch": "The two passwords are not the same.",
           "signup_sent": "If these details can be used, a 6-digit code is on its way to that e-mail address. "
                          "Type it below to finish creating your account.",
           "confirm": "Confirm", "start_over": "Start again", "logged_in": "Logged in as",
           "no_order": "I did not find that order on your account. Check the number and try again.",
           "another": "Check another order", "logout": "Log out", "delete": "Delete my account",
           "delete_note": "This deletes your account. Your orders stay in our shop records.",
           "delete_sure": "Yes, delete my account",
           "support_title": "Contact support",
           "support_intro": "Send a support request for staff review. Staff replies will appear in your ticket history here.",
           "ticket_subject": "Subject", "ticket_message": "Describe what you need help with",
           "ticket_send": "Submit support request", "ticket_empty": "You have not submitted any support requests yet.",
           "ticket_history": "My support request history", "ticket_status_pending": "Waiting for staff review",
           "ticket_status_answered": "Answered", "ticket_status_escalated": "Escalated to the support team",
           "ticket_order": "Related order", "ticket_created": "Support request submitted. Reference",
           "ticket_note": "Support requests and staff replies are saved until you delete your account. Other chat messages are not saved.",
           # [SLAID-3] [SLAID-4] forgot password
           "forgot": "Forgot password", "send_link": "Send me a reset link",
           "link_sent": f"If an account uses this address, a link to set a new password is on its way. "
                        f"It works for {accounts.RESET_MINUTES} minutes, once.",
           "new_password": "Set a new password", "set_password": "Save the new password",
           "password_changed": "Your password was changed. Log in with the new password.",
           "link_bad": accounts.BAD_LINK, "back_to_login": "Back to log in",
           # [LOGIK-1] the e-mail already has an account
           "exists": "This e-mail already exists in the system. Please log in.",
           "go_login": "Log in", "reset_here": "Forgot password? Click here to reset password.",
           # [TAMBAHAN-4] delete only after the password is typed again
           "delete_pw": "Type your password to confirm", "deleted": "Your account was deleted.",
           "tab_chat": "Order & chat", "tab_support": "Contact support", "tab_history": "My requests",
           "tab_account": "Account"},
    "ms": {"title": "Semak pesanan anda", "read": "Notis privasi", "choose": "Pilih satu butang di atas dahulu",
           "agree": "Setuju dan sembang AI", "without": "Teruskan tanpa AI", "end": "Tamatkan sembang",
           "ask_order": "Apakah nombor pesanan anda? Contohnya RG-1003.",
           "bad_order": "Nombor pesanan tidak dijumpai. Taip seperti yang tertulis, contohnya RG-1003.",
           "ask_email": "Apakah alamat e-mel pada pesanan itu?",
           "bad_email": "Itu bukan alamat e-mel. Sila taip semula.",
           "sent": "Jika butiran ini sepadan dengan pesanan, kod 6 digit sedang dihantar ke alamat e-mel tersebut. "
                   "Taip kod itu. Taip BARU untuk mula dengan butiran lain.",
           "bad_code": "Taip kod 6 digit, atau BARU untuk mula dengan butiran lain.",
           "verified": "Disahkan. Ini pesanan anda:", "ask_ai": "Anda boleh bertanya tentang pesanan ini.",
           "no_ai": "Sembang AI dimatikan, jadi ini pesanan anda daripada rekod kami:",
           "turn_on": "Hidupkan sembang AI", "withdraw": "Tarik balik persetujuan",
           "withdrawn": "Persetujuan ditarik balik. Sembang AI dimatikan.",
           "turned_on": "Sembang AI dihidupkan. Tanya tentang pesanan ini.", "download": "Muat turun data saya",
           "hint_order": "Nombor pesanan", "hint_email": "Alamat e-mel", "hint_code": "Kod 6 digit",
           "hint_ask": "Tanya tentang pesanan ini",
           "login": "Log masuk", "signup": "Cipta akaun", "password": "Kata laluan", "password2": "Ulang kata laluan",
           "full_name": "Nama penuh",
           "pw_rules": "Sekurang-kurangnya 8 aksara, termasuk huruf besar, huruf kecil dan simbol.",
           "pw_mismatch": "Kedua-dua kata laluan tidak sama.",
           "signup_sent": "Jika butiran ini boleh digunakan, kod 6 digit sedang dihantar ke alamat e-mel itu. "
                          "Taip kod di bawah untuk melengkapkan akaun anda.",
           "confirm": "Sahkan", "start_over": "Mula semula", "logged_in": "Log masuk sebagai",
           "no_order": "Pesanan itu tidak dijumpai pada akaun anda. Semak nombor dan cuba lagi.",
           "another": "Semak pesanan lain", "logout": "Log keluar", "delete": "Padam akaun saya",
           "delete_note": "Ini memadam akaun anda. Pesanan anda kekal dalam rekod kedai kami.",
           "delete_sure": "Ya, padam akaun saya",
           "support_title": "Hubungi sokongan",
           "support_intro": "Hantar permintaan sokongan untuk semakan staf. Balasan staf akan dipaparkan dalam sejarah tiket anda di sini.",
           "ticket_subject": "Tajuk", "ticket_message": "Terangkan bantuan yang anda perlukan",
           "ticket_send": "Hantar permintaan sokongan", "ticket_empty": "Anda belum menghantar sebarang permintaan sokongan.",
           "ticket_history": "Sejarah permintaan sokongan saya", "ticket_status_pending": "Menunggu semakan staf",
           "ticket_status_answered": "Telah dijawab", "ticket_status_escalated": "Dirujuk kepada pasukan sokongan",
           "ticket_order": "Pesanan berkaitan", "ticket_created": "Permintaan sokongan dihantar. Nombor rujukan",
           "ticket_note": "Permintaan sokongan dan balasan staf disimpan sehingga anda memadam akaun. Mesej sembang lain tidak disimpan.",
           # [SLAID-3] [SLAID-4] lupa kata laluan
           "forgot": "Lupa kata laluan", "send_link": "Hantar pautan set semula",
           "link_sent": f"Jika ada akaun dengan alamat ini, pautan untuk menetapkan kata laluan baharu sedang dihantar. "
                        f"Pautan sah selama {accounts.RESET_MINUTES} minit, sekali sahaja.",
           "new_password": "Tetapkan kata laluan baharu", "set_password": "Simpan kata laluan baharu",
           "password_changed": "Kata laluan anda telah ditukar. Log masuk dengan kata laluan baharu.",
           "link_bad": "Pautan ini telah tamat tempoh atau sudah digunakan. Minta pautan baharu di bawah Lupa kata laluan.",
           "back_to_login": "Kembali ke log masuk",
           # [LOGIK-1] e-mel sudah mempunyai akaun
           "exists": "E-mel ini sudah wujud dalam sistem. Sila log masuk.",
           "go_login": "Log masuk", "reset_here": "Lupa kata laluan? Klik di sini untuk set semula kata laluan.",
           # [TAMBAHAN-4] padam hanya selepas kata laluan ditaip semula
           "delete_pw": "Taip kata laluan anda untuk mengesahkan", "deleted": "Akaun anda telah dipadam.",
           "tab_chat": "Pesanan & sembang", "tab_support": "Hubungi sokongan", "tab_history": "Permintaan saya",
           "tab_account": "Akaun"},
}

st.set_page_config(page_title="Riverside Gadgets: check your order", page_icon="🛍️")
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] {
        background-color: #f8fafc;
        background-image:
            linear-gradient(rgba(255, 255, 255, 0.68), rgba(255, 255, 255, 0.76)),
            url("/app/static/customer-background.jpg");
        background-position: center;
        background-size: cover;
        background-attachment: fixed;
    }
    [data-testid="stHeader"] {
        background: rgba(255, 255, 255, 0.82);
    }
    </style>
    """,
    unsafe_allow_html=True,
)
language = privacy.LANGUAGES[st.radio("Language / Bahasa", list(privacy.LANGUAGES), horizontal=True, key="language")]
T = WORDS[language]
st.title("🛍️ Riverside Gadgets")
st.caption(T["title"])


@st.cache_resource(ttl=3600)
def housekeeping() -> None:
    privacy.purge()                                    # at most once an hour while the page is used


# nothing is asked of the visitor until the database and the privacy settings are ready
if privacy.problems():
    st.error("This page is not set up yet. Run: python manage.py check-db")
    st.stop()
try:
    with db.connect() as conn:
        conn.execute("SELECT 1 FROM challenges, notices, acknowledgements, consents, access_log, accounts, signup_challenges, "
                     "password_resets, login_sessions, customer_tickets LIMIT 1")
    housekeeping()
except (psycopg.Error, RuntimeError):
    st.error("The database is not ready. Run: python manage.py check-db")
    st.stop()

state = st.session_state
SESSION_KEYS = ("step", "ref", "messages", "history", "order_id", "email", "challenge", "signup", "sure", "seen", "tick",
                "tick_later",
                "login", "role", "reset_link", "flash") # login = session token [SLAID-8]; reset_link [SLAID-3]


def end_chat() -> None:
    if state.get("login"):
        accounts.end_session(state.login)              # [SLAID-8] the session is ended in the database too
    for name in SESSION_KEYS:
        state.pop(name, None)


if "step" in state and time.time() - state.get("seen", 0) > privacy.IDLE_MINUTES * 60:
    end_chat()
# [SLAID-8] every page load asks the database whether this sign-in is still valid. After "Log out" it is not,
# so going back in the browser (or a stale tab) shows the start again, never the signed-in page.
if state.get("email") and not accounts.session_active(state.get("login"), state.email):
    end_chat()
if state.get("email"):
    state.role = accounts.account_role(state.email)
    if state.role == "emp":
        st.switch_page("pages/staff_agent.py")
if "step" not in state:
    state.step, state.ref, state.messages, state.history = "notice", secrets.token_urlsafe(24), [], []
state.seen = time.time()

# [SLAID-3] [SLAID-4] opened from the reset e-mail: keep the link in the server session and take it out of the
# address bar at once, so it is not left in the browser history.
if "reset" in st.query_params:
    state.reset_link = st.query_params["reset"]
    st.query_params.clear()


def say(text: str, who: str = "assistant") -> None:
    state.messages.append((who, text))


def mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


def choose(ai: bool) -> None:
    if ai and not state.get("tick"):
        return
    privacy.record_choice(state.ref, language, ai)
    state.step = "auth"


def current_order() -> dict | None:
    return verify.find_order(state.order_id, state.email)


def received() -> None:
    """One message from the customer. Before verification, plain code reads it: nothing goes to the AI.
    The transcript never keeps the raw text, only the part that was used, masked or redacted."""
    text = (state.typed or "").strip()
    state.seen = time.time()
    if state.step == "order":
        found = re.search(r"\b[A-Za-z]{2}-\d{3,10}\b", text)
        say(found.group().upper() if found else "...", "user")
        if not found:
            say(T["bad_order"])
            return
        order_id = found.group().upper()
        if not verify.find_order(order_id, state.email):      # only an order of the e-mail address of this account
            privacy.log(state.email, order_id, "order_not_on_account")
            say(T["no_order"])
            return
        state.order_id, state.step = order_id, "ready"
        privacy.link(state.ref, state.email, order_id)
        privacy.log(state.email, order_id, "order_checked")
        say(f"{T['verified']}\n{tools.describe_order(current_order())}")
        if privacy.has_consent(state.ref):
            say(T["ask_ai"])
    elif state.step == "ready":
        order = current_order()
        if not order:
            end_chat()
        elif not privacy.has_consent(state.ref):          # straight from the records: no AI, nothing sent abroad
            say(privacy.redact(text), "user")
            say(f"{T['no_ai']}\n{tools.describe_order(order)}")
        else:
            try:
                with st.spinner("..."):
                    sent, reply = chat.ask(order, state.email, state.ref, text, state.history)
                say(sent, "user")
                say(reply)
                state.history += [{"role": "customer", "content": sent}, {"role": "agent", "content": reply}]
            except chat.ChatError as error:
                say(str(error))


def start_order() -> None:
    state.step = "order"
    say(f"{T['logged_in']} {mask(state.email)}")
    say(T["ask_order"])


def another_order() -> None:
    state.step, state.history = "order", []
    state.pop("order_id", None)
    say(T["ask_order"])


def switch_tab(tab: str) -> None:
    """[LOGIK-1] the buttons under 'e-mail already exists' open the Log in or the Forgot password tab."""
    state.auth_mode = tab


def turn_on() -> None:
    if state.get("tick_later"):
        privacy.give_consent(state.ref, state.email, state.order_id, language)
        say(WORDS[language]["turned_on"])


def take_back() -> None:
    privacy.withdraw(state.ref, state.email, state.order_id)
    state.history = []
    state.pop("tick", None)
    state.pop("tick_later", None)
    say(WORDS[language]["withdrawn"])


# [SLAID-3] [SLAID-4] opened from the reset e-mail: the new-password form comes FIRST, before the notice and the chat.
# (Only a new password is typed here, for an account whose owner already saw the notice when creating it.)
if state.get("reset_link"):
    st.subheader(T["new_password"])
    if not accounts.check_reset(state.reset_link):                       # older than 30 minutes, or already used
        st.error(T["link_bad"])
    else:
        with st.form("reset_form", clear_on_submit=True):
            password = st.text_input(T["password"], type="password", max_chars=accounts.MAX_PASSWORD)
            again = st.text_input(T["password2"], type="password", max_chars=accounts.MAX_PASSWORD)
            st.caption(T["pw_rules"])
            go = st.form_submit_button(T["set_password"], type="primary")
        if go:
            if password != again:
                st.error(T["pw_mismatch"])
            else:
                try:
                    accounts.finish_reset(state.reset_link, password)
                except accounts.AccountError as error:
                    st.error(str(error))
                else:
                    state.pop("reset_link", None)
                    state.flash = T["password_changed"]
                    st.rerun()
    st.button(T["back_to_login"], on_click=lambda: state.pop("reset_link", None))
    st.stop()

if flash := state.pop("flash", None):                                    # e.g. "Your password was changed"
    st.success(flash)

if state.step != "notice":
    st.button(T["logout"] if state.get("email") else T["end"], on_click=end_chat)

# [BARU] emoji avatars: they need no icon font, so the name "smart_toy" can never show over the picture
AVATAR = {"assistant": "🤖", "user": "🙂"}

def order_card(order: dict) -> None:
    with st.container(border=True):
        a, b, c = st.columns(3)
        a.metric(T["hint_order"], order["order_id"])
        b.metric("Status", order["status"].title())
        c.metric("RM", f"{order['amount_rm']:.2f}")
        st.caption(f"{order['item']} · {order['ordered_days_ago']} days")


def customer_view() -> None:
    """Keep order chat, support requests, history and account controls in separate tabs."""
    chat_tab, support_tab, history_tab, account_tab = st.tabs(
        [T["tab_chat"], T["tab_support"], T["tab_history"], T["tab_account"]])
    order = current_order() if state.step == "ready" else None
    if state.step == "ready" and not order:
        end_chat()
        st.rerun()

    with chat_tab:
        if order:
            order_card(order)
        with st.container(height=460):
            with st.chat_message("assistant", avatar=AVATAR["assistant"]):
                with st.expander(T["read"]):
                    st.markdown(privacy.notice(language))
            for who, text in state.messages:
                with st.chat_message(who, avatar=AVATAR[who]):
                    st.text(text)
        st.chat_input(T[{"order": "hint_order", "ready": "hint_ask"}[state.step]],
                      key="typed", on_submit=received, max_chars=chat.MAX_QUESTION)
        if order:
            if privacy.has_consent(state.ref):
                st.button(T["withdraw"], on_click=take_back)
            else:
                st.checkbox(privacy.consent_wording(language), key="tick_later")
                st.button(T["turn_on"], on_click=turn_on, disabled=not state.get("tick_later"))
            st.button(T["another"], on_click=another_order)

    with support_tab:
        st.subheader(T["support_title"])
        st.caption(T["support_intro"])
        with st.container(border=True):
            with st.form("customer_ticket_form", clear_on_submit=True):
                ticket_subject = st.text_input(T["ticket_subject"], max_chars=customer_tickets.MAX_SUBJECT)
                ticket_message = st.text_area(T["ticket_message"], max_chars=customer_tickets.MAX_MESSAGE, height=140)
                related_order = state.order_id if state.get("step") == "ready" else None
                if related_order:
                    st.caption(f"{T['ticket_order']}: {related_order}")
                st.caption(T["ticket_note"])
                submit_ticket = st.form_submit_button(T["ticket_send"], type="primary")
        if submit_ticket:
            try:
                ticket_id = customer_tickets.create(state.email, ticket_subject, ticket_message, related_order)
            except customer_tickets.TicketError as error:
                st.error(str(error))
            else:
                st.success(f"{T['ticket_created']} #{ticket_id}.")

    with history_tab:
        st.subheader(T["ticket_history"])
        tickets = customer_tickets.for_customer(state.email)
        if not tickets:
            st.info(T["ticket_empty"])
        else:
            status_labels = {
                "pending_approval": T["ticket_status_pending"],
                "answered": T["ticket_status_answered"],
                "escalated": T["ticket_status_escalated"],
            }
            for ticket in tickets:
                created = ticket["created_at"].astimezone().strftime("%Y-%m-%d %H:%M")
                label = f"#{ticket['id']} · {ticket['subject']} · {status_labels[ticket['status']]} · {created}"
                with st.expander(label):
                    if ticket["order_id"]:
                        st.caption(f"{T['ticket_order']}: {ticket['order_id']}")
                    st.markdown("**Your request**")
                    st.text(ticket["message"])
                    if ticket["staff_reply"]:
                        st.markdown("**Support team reply**")
                        st.text(ticket["staff_reply"])

    with account_tab:
        if order:
            st.download_button(T["download"], json.dumps(
                privacy.export(state.email, order), indent=2, ensure_ascii=False),
                "my_data.json", "application/json", on_click=privacy.log,
                args=(state.email, state.order_id, "data_downloaded"))
        with st.expander(T["delete"]):
            st.caption(T["delete_note"])
            with st.form("delete_form", clear_on_submit=True):
                confirm_password = st.text_input(T["delete_pw"], type="password", max_chars=accounts.MAX_PASSWORD)
                sure = st.checkbox(T["delete_sure"])
                gone = st.form_submit_button(T["delete"])
            if gone and sure:
                try:
                    accounts.delete_account(state.email, confirm_password)
                except accounts.AccountError as error:
                    st.error(str(error))
                else:
                    end_chat()
                    state.flash = T["deleted"]
                    st.rerun()
            elif gone:
                st.error(T["delete_sure"] + " ?")


if state.get("email") and state.get("role") == "customer" and state.step in ("order", "ready"):
    customer_view()
    st.stop()

window = st.container(height=460)
with window:
    with st.chat_message("assistant", avatar=AVATAR["assistant"]):   # the first message of every chat is the notice
        if state.step == "notice":
            st.markdown(privacy.notice(language))
        else:
            with st.expander(T["read"]):
                st.markdown(privacy.notice(language))
    for who, text in state.messages:
        with st.chat_message(who, avatar=AVATAR[who]):
            st.text(text)                              # st.text: shown as it is, never as a page

if state.step == "notice":
    st.checkbox(privacy.consent_wording(language), key="tick")             # never ticked in advance
    agree, without = st.columns(2)
    agree.button(T["agree"], type="primary", on_click=choose, args=(True,), disabled=not state.get("tick"), width="stretch")
    without.button(T["without"], on_click=choose, args=(False,), width="stretch")
    st.chat_input(T["choose"], disabled=True)          # nothing can be typed before the notice and a choice
    st.stop()

if state.step == "auth":
    # [SLAID-1] create account, [SLAID-2] log in, [SLAID-3] forgot password: three tabs
    mode = st.radio("", [T["login"], T["signup"], T["forgot"]], horizontal=True, key="auth_mode",
                    label_visibility="collapsed")
    if mode == T["login"]:
        with st.form("login_form", clear_on_submit=True):
            email = st.text_input(T["hint_email"], max_chars=254)
            # [TAMBAHAN-3] type="password" gives an eye icon: the person can see what was typed
            password = st.text_input(T["password"], type="password", max_chars=accounts.MAX_PASSWORD)
            go = st.form_submit_button(T["login"], type="primary")
        if go:
            try:
                state.email = accounts.log_in(email, password)           # [SLAID-5] wrong-password limit inside
            except accounts.AccountError as error:
                st.error(str(error))
            else:
                state.login = accounts.start_session(state.email)        # [SLAID-8]
                state.role = accounts.account_role(state.email)
                if state.role == "emp":
                    st.switch_page("pages/staff_agent.py")
                else:
                    start_order()
                    st.rerun()
    elif mode == T["forgot"]:                                            # [SLAID-3] [SLAID-6]
        with st.form("forgot_form", clear_on_submit=True):
            email = st.text_input(T["hint_email"], max_chars=254)
            go = st.form_submit_button(T["send_link"], type="primary")
        if go:
            try:
                accounts.request_reset(email)
            except accounts.AccountError as error:
                st.error(str(error))
            else:
                st.info(T["link_sent"])
    elif not state.get("signup"):
        with st.form("signup_form", clear_on_submit=True):
            name = st.text_input(T["full_name"], max_chars=100)
            email = st.text_input(T["hint_email"], max_chars=254)
            password = st.text_input(T["password"], type="password", max_chars=accounts.MAX_PASSWORD)
            again = st.text_input(T["password2"], type="password", max_chars=accounts.MAX_PASSWORD)
            st.caption(T["pw_rules"])
            go = st.form_submit_button(T["signup"], type="primary")
        if go:
            if password != again:
                st.error(T["pw_mismatch"])
            else:
                try:
                    name = accounts.clean_name(name)
                    email = accounts.clean_email(email)                  # [TAMBAHAN-1]
                    challenge, hashed = accounts.request_signup(name, email, password)   # [TAMBAHAN-2] length checked
                except accounts.AccountExists:                           # [LOGIK-1] no code is sent
                    st.warning(T["exists"])
                    go_login, go_reset = st.columns([1, 3])
                    go_login.button(T["go_login"], on_click=switch_tab, args=(T["login"],))
                    go_reset.button(T["reset_here"], type="tertiary", on_click=switch_tab, args=(T["forgot"],))
                except accounts.AccountError as error:
                    st.error(str(error))
                else:
                    state.signup = {"email": email, "challenge": challenge, "hash": hashed}
                    st.rerun()
    else:
        pending = state.signup
        st.info(T["signup_sent"])
        with st.form("code_form", clear_on_submit=True):
            code = st.text_input(T["hint_code"], max_chars=6)
            go = st.form_submit_button(T["confirm"], type="primary")
        if go:
            try:
                accounts.confirm_signup(pending["challenge"], code, pending["email"], pending["hash"])
            except accounts.AccountError as error:
                st.error(str(error))
            else:
                state.email = pending["email"]
                state.login = accounts.start_session(state.email)        # [SLAID-8]
                state.role = "customer"
                state.pop("signup", None)
                start_order()
                st.rerun()
        st.button(T["start_over"], on_click=lambda: state.pop("signup", None))
    st.stop()
