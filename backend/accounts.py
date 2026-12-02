"""accounts.py - customer accounts for order_app.py (slide "For Option 2: log in page").

   [SLAID-1] create account   request_signup -> confirm_signup (6-digit code by e-mail)
   [SLAID-2] log in           log_in, then start_session
   [SLAID-3] forgot password  request_reset -> check_reset -> finish_reset (a link by e-mail)
   [SLAID-4] the link works RESET_MINUTES (30) minutes, and only once
   [SLAID-5] at most MAX_WRONG_PER_MINUTE wrong passwords in 1 minute, then locked for LOCK_MINUTES
   [SLAID-6] at most RESETS_PER_DAY reset requests per e-mail address in 24 hours
   [SLAID-7] the password travels only over HTTPS (.streamlit/config.toml), is kept only as a scrypt hash,
             and is never written to a log
   [SLAID-8] log out ends the session in the database; every page load checks it

   Second slide "For Option 2: log in page":
   [TAMBAHAN-1] e-mail format is checked (clean_email)        [TAMBAHAN-2] password length and character rules
   [TAMBAHAN-3] the eye icon shows what was typed (order_app)  [TAMBAHAN-4] delete account needs the password again
   Slide "Logic Control - Log In":
   [LOGIK-1] sign-up checks the database first; an existing e-mail is told to log in or reset the password

Log in and forgot password answer the same whether or not an account exists. Sign-up does not, because
[LOGIK-1] asks for it; the rate limits on codes keep that from being used to test many addresses quickly.
"""
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading

import db
import gmail_tool
import privacy

log = logging.getLogger("accounts")

MIN_PASSWORD, MAX_PASSWORD = 8, 128
CODE_TRIES, CODE_WAIT_SECONDS, CODES_PER_HOUR = 5, 60, 3
CODES_ALL_PER_HOUR = 100                                    # all addresses together, so Gmail cannot be used for spam
MAX_WRONG_PER_MINUTE, LOCK_MINUTES = 5, 15                  # [SLAID-5]
RESET_MINUTES, RESETS_PER_DAY, RESET_WAIT_SECONDS = 30, 20, 60  # [SLAID-4] [SLAID-6]
EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[a-z]{2,}")

WRONG_LOGIN = "The e-mail address or the password is not right."
LOCKED = f"Too many wrong passwords. Try again in {LOCK_MINUTES} minutes, or use Forgot password."
WRONG_CODE = "That code did not work. Check it, or start again."
BAD_LINK = "This link has expired or was already used. Ask for a new one under Forgot password."


class AccountError(Exception):
    """A message that is safe to show the person."""


class AccountExists(AccountError):
    """[LOGIK-1] Sign-up with an e-mail address that already has an account: the screen tells the person to log in."""


def clean_email(email: str) -> str:
    """[TAMBAHAN-1] the e-mail must look like name@domain.xx before anything else is done."""
    email = (email or "").strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise AccountError("Enter a valid e-mail address.")
    return email


def clean_name(name: str) -> str:
    name = (name or "").strip()
    if not name or len(name) > 100 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise AccountError("Enter a name of up to 100 characters.")
    return name


def check_password(password: str) -> str:
    """[TAMBAHAN-2] Require length, uppercase, lowercase and a non-space symbol."""
    password = password or ""
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(f"The password needs {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
    if (not any(char.isupper() for char in password)
            or not any(char.islower() for char in password)
            or not any(not char.isalnum() and not char.isspace() for char in password)):
        raise AccountError("The password needs an uppercase letter, a lowercase letter, and a symbol.")
    return password


# ---- [SLAID-7] passwords are kept only as a slow, salted scrypt hash (Python standard library, nothing to install)
N, R, P = 2 ** 14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32, maxmem=64 * 1024 * 1024)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                              dklen=len(digest) // 2, maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(test.hex(), digest)


DUMMY = hash_password(secrets.token_hex(16))   # a missing account takes as long to check as a wrong password


def _send(email: str, subject: str, body: str, event: str) -> None:
    try:
        gmail_tool.send_email(email, subject, body)
    except gmail_tool.MailError as error:
        log.error("%s not sent (%s)", event, type(error).__name__)
        privacy.log(email, None, f"{event}_not_sent")


def _send_later(email: str, subject: str, body: str, event: str) -> None:
    """In the background: the page answers just as fast whether or not an e-mail goes out."""
    threading.Thread(target=_send, args=(email, subject, body, event), daemon=True).start()


# ---- [SLAID-1] create an account
def request_signup(name: str, email: str, password: str) -> tuple[str, str]:
    """Returns (challenge id, password hash). The hash, never the password, waits in the session for the code."""
    name, email, password = clean_name(name), clean_email(email), check_password(password)
    key = privacy.fingerprint(email)
    challenge, code = secrets.token_urlsafe(24), f"{secrets.randbelow(1_000_000):06d}"
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("signup:" + key,))
        # [LOGIK-1] check the database BEFORE a code is sent: an existing address is told to log in instead
        taken = conn.execute("SELECT 1 FROM accounts WHERE email_hash = %s", (key,)).fetchone()
    if taken:
        privacy.log(email, None, "signup_existing_email")
        raise AccountExists("This e-mail already exists in the system. Please log in.")
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("signup:" + key,))
        counts = conn.execute(
            """SELECT count(*) AS hour,
                      count(*) FILTER (WHERE created_at > now() - make_interval(secs => %s)) AS just_now
               FROM signup_challenges WHERE email_hash = %s AND created_at > now() - interval '1 hour'""",
            (CODE_WAIT_SECONDS, key)).fetchone()
        if counts["just_now"]:
            raise AccountError("Please wait one minute before asking for another code.")
        if counts["hour"] >= CODES_PER_HOUR:
            raise AccountError("Too many codes were asked for. Please try again in an hour.")
        everyone = conn.execute("SELECT count(*) AS n FROM signup_challenges "
                                "WHERE created_at > now() - interval '1 hour'").fetchone()["n"]
        if everyone >= CODES_ALL_PER_HOUR:
            raise AccountError("Too many codes were asked for. Please try again in an hour.")
        conn.execute("""INSERT INTO signup_challenges (id, email_hash, customer_name, code_hash, expires_at)
                        VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s))""",
                     (challenge, key, name, privacy.fingerprint(f"{challenge}:{code}"), privacy.CODE_MINUTES))
        privacy.record(conn, email, None, "signup_code_requested")
    hashed = hash_password(password)
    _send_later(email, "Your code to create an account",
                f"Your code is {code}. It works for {privacy.CODE_MINUTES} minutes.\n"
                "If you did not ask for it, ignore this e-mail. Do not share the code.", "signup_code")
    return challenge, hashed


def confirm_signup(challenge: str, code: str, email: str, hashed: str) -> None:
    email = clean_email(email)
    key = privacy.fingerprint(email)
    if not (hashed or "").startswith("scrypt$"):
        raise AccountError(WRONG_CODE)
    with db.connect() as conn:                   # the try is counted (and saved) before the code is compared
        row = conn.execute(
            """UPDATE signup_challenges SET tries = tries + 1
               WHERE id = %s AND email_hash = %s AND NOT used AND expires_at > now() AND tries < %s
               RETURNING code_hash, customer_name""", (challenge, key, CODE_TRIES)).fetchone()
    if not row or not row["customer_name"] or not hmac.compare_digest(row["code_hash"],
                                          privacy.fingerprint(f"{challenge}:{(code or '').strip()}")):
        raise AccountError(WRONG_CODE)
    with db.connect() as conn:
        used = conn.execute("UPDATE signup_challenges SET used = true WHERE id = %s AND NOT used",
                            (challenge,)).rowcount
        made = used and conn.execute("""INSERT INTO accounts (email_hash, customer_name, password_hash, email_verified_at)
                                        VALUES (%s, %s, %s, now())
                                        ON CONFLICT (email_hash) DO NOTHING""",
                                     (key, row["customer_name"], hashed)).rowcount
        if made:
            privacy.record(conn, email, None, "account_created")
    if not made:
        raise AccountError(WRONG_CODE)


# ---- [SLAID-2] [SLAID-5] log in, with a limit on wrong passwords
def log_in(email: str, password: str) -> str:
    email = clean_email(email)
    key = privacy.fingerprint(email)
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("login:" + key,))
        seen = conn.execute(
            """SELECT count(*) FILTER (WHERE event = 'login_failed'
                                       AND created_at > now() - interval '1 minute') AS wrong,
                      count(*) FILTER (WHERE event = 'login_locked') AS locked
               FROM access_log
               WHERE email_hash = %(key)s AND created_at > now() - make_interval(mins => %(lock)s)
                 AND created_at > coalesce((SELECT max(created_at) FROM access_log
                                            WHERE email_hash = %(key)s AND event = 'password_reset'), '-infinity')""",
            {"key": key, "lock": LOCK_MINUTES}).fetchone()
        # note: no raise inside this block, or the log lines below would be undone with the transaction
        if seen["wrong"] >= MAX_WRONG_PER_MINUTE or seen["locked"]:
            privacy.record(conn, email, None, "login_blocked")
            problem = LOCKED
        else:
            account = conn.execute("SELECT password_hash FROM accounts WHERE email_hash = %s AND email_verified_at IS NOT NULL",
                                   (key,)).fetchone()
            right = password_matches(password or "", account["password_hash"] if account else DUMMY)
            if account and right:
                conn.execute("""UPDATE accounts SET failed_logins = 0, locked_until = NULL, last_login_at = now()
                                WHERE email_hash = %s""", (key,))
                privacy.record(conn, email, None, "logged_in")
                problem = None
            else:
                privacy.record(conn, email, None, "login_failed")
                conn.execute("UPDATE accounts SET failed_logins = failed_logins + 1 WHERE email_hash = %s", (key,))
                problem = WRONG_LOGIN
                if seen["wrong"] + 1 >= MAX_WRONG_PER_MINUTE:      # the same lock whether or not the account exists
                    privacy.record(conn, email, None, "login_locked")
                    conn.execute("""UPDATE accounts SET locked_until = now() + make_interval(mins => %s)
                                    WHERE email_hash = %s""", (LOCK_MINUTES, key))
                    problem = LOCKED
    if problem:
        raise AccountError(problem)
    return email


def account_role(email: str) -> str:
    email = clean_email(email)
    with db.connect() as conn:
        row = conn.execute("SELECT role FROM accounts WHERE email_hash = %s",
                           (privacy.fingerprint(email),)).fetchone()
    if not row:
        raise AccountError(WRONG_LOGIN)
    return row["role"]


# ---- [SLAID-8] sessions kept in the database
def start_session(email: str) -> str:
    """A random token for this sign-in. Only its fingerprint is stored."""
    token = secrets.token_urlsafe(32)
    with db.connect() as conn:
        conn.execute("INSERT INTO login_sessions (token_hash, email_hash) VALUES (%s, %s)",
                     (privacy.fingerprint(token), privacy.fingerprint(email)))
    return token


def session_active(token: str | None, email: str) -> bool:
    """False after log out, after a password reset, or after IDLE_MINUTES without use."""
    if not token:
        return False
    with db.connect() as conn:
        row = conn.execute(
            """UPDATE login_sessions SET last_seen_at = now()
               WHERE token_hash = %s AND email_hash = %s AND ended_at IS NULL
                 AND last_seen_at > now() - make_interval(mins => %s)
               RETURNING 1""", (privacy.fingerprint(token), privacy.fingerprint(email), privacy.IDLE_MINUTES)).fetchone()
    return bool(row)


def end_session(token: str | None) -> None:
    if token:
        with db.connect() as conn:
            conn.execute("UPDATE login_sessions SET ended_at = now() WHERE token_hash = %s AND ended_at IS NULL",
                         (privacy.fingerprint(token),))


# ---- [SLAID-3] [SLAID-4] [SLAID-6] forgot password
def request_reset(email: str) -> None:
    """E-mails a link that works RESET_MINUTES minutes, once. The screen answers the same for any address."""
    email = clean_email(email)
    key = privacy.fingerprint(email)
    token = secrets.token_urlsafe(32)
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("reset:" + key,))
        counts = conn.execute(
            """SELECT count(*) AS day,
                      count(*) FILTER (WHERE created_at > now() - make_interval(secs => %s)) AS just_now
               FROM password_resets WHERE email_hash = %s AND created_at > now() - interval '24 hours'""",
            (RESET_WAIT_SECONDS, key)).fetchone()
        if counts["just_now"]:
            raise AccountError("Please wait one minute before asking for another link.")
        if counts["day"] >= RESETS_PER_DAY:                                          # [SLAID-6]
            raise AccountError(f"A reset link can be asked for {RESETS_PER_DAY} times in 24 hours. "
                               "Please try again tomorrow, or contact us.")
        exists = conn.execute("SELECT 1 FROM accounts WHERE email_hash = %s", (key,)).fetchone()
        conn.execute("""INSERT INTO password_resets (token_hash, email_hash, expires_at)
                        VALUES (%s, %s, now() + make_interval(mins => %s))""",          # [SLAID-4]
                     (privacy.fingerprint(token), key, RESET_MINUTES))
        privacy.record(conn, email, None, "reset_requested")
    if exists:
        link = f"{os.environ.get('APP_URL', 'https://127.0.0.1:8614').rstrip('/')}/?reset={token}"
        _send_later(email, "Set a new password / Tetapkan kata laluan baharu",
                    f"Open this link to set a new password. It works for {RESET_MINUTES} minutes, once:\n{link}\n\n"
                    f"Buka pautan ini untuk menetapkan kata laluan baharu. Sah selama {RESET_MINUTES} minit, sekali sahaja.\n\n"
                    "If you did not ask for it, ignore this e-mail: your password stays the same.\n"
                    "Jika anda tidak memintanya, abaikan e-mel ini.", "reset_link")


def check_reset(token: str | None) -> bool:
    if not token or len(token) > 100:
        return False
    with db.connect() as conn:
        return bool(conn.execute("SELECT 1 FROM password_resets WHERE token_hash = %s AND NOT used AND expires_at > now()",
                                 (privacy.fingerprint(token),)).fetchone())


def finish_reset(token: str, password: str) -> None:
    hashed = hash_password(check_password(password))
    with db.connect() as conn:
        row = conn.execute("""UPDATE password_resets SET used = true
                              WHERE token_hash = %s AND NOT used AND expires_at > now() RETURNING email_hash""",
                           (privacy.fingerprint(token or ""),)).fetchone()
        changed = bool(row) and conn.execute(
            "UPDATE accounts SET password_hash = %s, failed_logins = 0, locked_until = NULL WHERE email_hash = %s",
            (hashed, row["email_hash"])).rowcount
        if changed:
            key = row["email_hash"]
            conn.execute("UPDATE password_resets SET used = true WHERE email_hash = %s", (key,))   # other links stop
            conn.execute("UPDATE login_sessions SET ended_at = now() WHERE email_hash = %s AND ended_at IS NULL",
                         (key,))                                                                 # signed out everywhere
            conn.execute("INSERT INTO access_log (email_hash, order_id, event) VALUES (%s, NULL, 'password_reset')",
                         (key,))
    if not changed:
        raise AccountError(BAD_LINK)


def delete_account(email: str, password: str) -> None:
    """[TAMBAHAN-4] The account is deleted only after the person types their password again.
    log_in does the check, so the wrong-password limit [SLAID-5] protects this too."""
    try:
        log_in(email, password)
    except AccountError as error:
        raise AccountError(LOCKED if str(error) == LOCKED else "The password is not right. "
                           "The account was not deleted.") from None
    key = privacy.fingerprint(email)
    with db.connect() as conn:
        conn.execute("DELETE FROM customer_tickets WHERE customer_email_hash = %s", (key,))
        for table in ("login_sessions", "password_resets", "signup_challenges", "accounts"):
            conn.execute(f"DELETE FROM {table} WHERE email_hash = %s", (key,))
        privacy.record(conn, email, None, "account_deleted")
