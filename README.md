# CR3 Case 1: customer accounts, staff desk, order checks and privacy notice

**Request:** the customer creates an account before checking an order. Account sign-up requires a name, e-mail address
and password confirmation; the password is stored only as a salted hash.
**Rule set:** Personal Data Protection Act 2010 (Act 709, "PDPA") as amended in 2024, and the Personal Data Protection
Regulations 2013. This is an engineering reading of those rules, **not legal advice**: have your lawyer or data
protection officer approve the notice and the choices below.

This folder is an add-on to your app (`GenerativeAI\SupportDesk_Langgraph`). It changes none of your files: you run it
in a copy.

## The flow

```
open the chat
  first message = privacy notice (BM or English); typing is switched off
     [ ] consent box (unticked)   [Agree and chat with AI]   [Continue without AI]
  -> create account (name, e-mail, password and confirmation) or log in / reset password
  -> role `customer`: check orders; role `emp`: open the staff agent desk
  -> order number -> e-mail on the order -> 6-digit code by e-mail
  -> order status; questions answered by AI (agreed) or from the records (not agreed)
  -> customer may submit a support ticket; staff reviews and replies in the shared account system
```

After customer login, the screen is organized into **Order & chat**, **Contact support**, **My requests** and
**Account** tabs.
The customer page uses `static/customer-background.jpg` as its background; Streamlit static-file serving is enabled
in `.streamlit/config.toml`.

## Screenshots

These screenshots use the application's sample data.

### Login page

![Login page](docs/screenshots/login.png)

### Customer page

![Customer page](docs/screenshots/customer.png)

### Staff page

![Staff page](docs/screenshots/staff.png)

Before verification, plain code reads what is typed. Nothing goes to the AI until the person has agreed **and** the
order is verified.

## What is collected

| Data | Collected? | Why |
|---|---|---|
| Account name and e-mail | Yes; e-mail is kept as a fingerprint | Create the account and associate orders |
| Password | Yes; only its salted hash is stored | Secure the account; at least 8 characters with uppercase, lowercase and a symbol |
| Order number | Yes | Says which order |
| E-mail address on the order | Yes, kept as a fingerprint | The code goes there |
| One-time 6-digit code | Yes, kept as a fingerprint | Order number and e-mail are not secrets |
| Chat messages | Not saved | Gone when the chat ends |
| IC or passport number, birth date, address, phone | **No** | Not needed (s.6(3)) |

## Notice and consent: when, and what is stored

| Moment | Table | What is saved |
|---|---|---|
| A button under the notice is pressed | `acknowledgements` | Random chat reference, notice version, language, time |
| Same, if "Agree and chat with AI" | `consents` | The same, plus the purpose `ai_chat` |
| The order is verified | both | The e-mail fingerprint and order number are added to those rows |
| "Turn on the AI chat" later | `consents` | A new row |
| "Withdraw my consent" | `consents` | Withdrawal time; the AI stops at once |
| Any version shown | `notices` | The exact wording in both languages |

- The consent box is separate and unticked. "Continue without AI" still shows the order.
- Showing a customer their own order is needed for their contract, so it does not depend on consent (s.6(2)(a)).
- **Each new chat shows the notice and asks again**.
- Records of chats that never reach a verified order are deleted after one day.

## What the rules ask, and what this case does

| Rule | Source | Here |
|---|---|---|
| Consent, or a listed exception such as a contract | s.6(1), s.6(2) | Order view: contract. AI chat: consent |
| Adequate but not excessive | s.6(3) | Account name, e-mail, password hash, order number and code |
| Written notice with the required contents | s.7(1), reg 4 | `privacy_notice.md` |
| Given at or before collection, in Bahasa Malaysia and English | s.7(2), s.7(3) | First message of every chat; language switch |
| Consent recorded, set apart, provable | reg 3(1), (2), (5) | Own box; `consents` and `notices` |
| Under 18: consent from a parent or guardian | reg 3(3) | The box says "18 or older" |
| Disclosure only for the stated purpose | s.8, reg 5 | Order shown only when number, e-mail and code agree |
| Security steps | s.9, reg 6 | Codes expire, 5 tries, rate limits, same answer for any details, access log |
| Not kept longer than needed | s.10 | Automatic deletion; chat not saved |
| Access and correction, within 21 days | s.30, s.31, s.34, s.35 | "Download my data"; contact for corrections |
| Withdraw consent | s.38 | One button; checked before every question |
| Sending data outside Malaysia | s.129(2), (3) | AI: consent after notice (3)(a). Gmail: contract (3)(b), **confirm this** |

## Build order

| Step | File | What goes in it |
|---|---|---|
| 1 | `privacy_notice.md` | The notice in both languages |
| 2 | `schema.sql` | Codes, accounts, staff roles, work metrics and privacy records |
| 3 | `db.py` | Connection to PostgreSQL |
| 4 | `privacy.py` | Notice, records, redaction, data export, deletion |
| 5 | `manage.py` | Key, database setup and check, purge |
| 6 | `verify.py` | Check the details and the e-mail code |
| 7 | `chat.py` | The chat graph about one verified order |
| 8 | `order_app.py` | The shared login and customer chat |
| 9 | `pages/staff_agent.py`, `staff_desk.py`, `staff_work.py` | Staff route, approval queue and dashboard |
| | `redaction.py` | Redacts personal data from LangGraph model prompts |
| | `.env.example` | Safe local settings template |

The LangGraph support assistant uses `graph.py`, `tools.py` and `gmail_tool.py`; its customer text and order facts are
redacted before model calls.

## Setup

**1. Copy your app**, then copy all files of this folder into the copy.


**2. Install the pinned packages.** Then copy `.env.example` to `.env` and fill in the values locally. Do not replace an
existing `.env` without keeping its required settings. Never commit or share `.env`; `.gitignore` excludes it.

```powershell
python -m pip install -r requirements.txt
```

```powershell
Copy-Item .env.example .env
```

**3. Make your key**, then add the printed `PRIVACY_KEY` to `.env`.

```powershell
python manage.py new-key
```

`.env` must also have `LLM_PROVIDER`, `LLM_MODEL`, the API key for the selected provider, `GMAIL_ADDRESS` and
`GMAIL_APP_PASSWORD`, spelled exactly like this.

**4. Create the database** `cr3_case1` on your PostgreSQL server (port 5432). It asks for the admin sign-in once and
does not save it.

```powershell
python manage.py setup-db
```

```powershell
python manage.py check-db
```

**5. Create the staff login** (the password is requested securely in the terminal; staff cannot self-register):

```powershell
python manage.py create-staff
```

**6. Generate a local HTTPS certificate.** Do this on your computer after extracting/cloning the project. The private
key is local-only and must not be committed.

```powershell
python make_cert.py
```

**7. Optional: use your Gmail for local sample verification.** This changes addresses in `data\`; do not commit those
changes or upload real customer e-mails.

```powershell
python manage.py use-my-address
```

**8. Start the shared login page:**

```powershell
python -m streamlit run order_app.py --server.port 8614 --server.address 127.0.0.1
```

Open https://127.0.0.1:8614. The local self-signed certificate shows a browser warning. **Codes are sent for real
through Gmail.**

After login, a `customer` account goes to order checking; an `emp` account goes to the staff desk. The staff desk has
New case, Pending approval, Ticket history and Work dashboard tabs. Customer tickets submitted from the customer page
appear under Pending approval. Staff can approve and reply or escalate with a reply; customers see the response in
their own ticket history. Ticket messages and staff replies remain in PostgreSQL until the customer deletes their
account. Other chat messages are not saved. Dashboard counts combine customer tickets and agent cases. Completed
counts include replies and escalations; the 7-day count includes today. Pending-today means requests created today
that still await review. The separate LangGraph agent review queue still uses its in-memory checkpoint and cannot
resume after the server process restarts.

## Try it

| # | Do | Expect |
|---|---|---|
| 1 | Open the page | The notice; both chat buttons below it; typing is off; "Agree" is greyed out |
| 2 | Tick the box, "Agree and chat with AI" | It asks for the order number |
| 3 | `RG-1003`, then `yourname+mei@gmail.com`, then the code | The order is shown |
| 4 | `My IC is 900101-14-5678, where is my parcel?` | The IC number shows as removed |
| 5 | Ask about `RG-1002` | Refused without calling the AI |
| 6 | "Withdraw my consent", ask again | Answered from the records, no AI |
| 7 | pgAdmin, database `cr3_case1`: `SELECT * FROM consents;` | Your record with the withdrawal time |
| 8 | Wait a minute, "End chat", "Continue without AI", verify `RG-1003` again | The order, no AI |

One address can ask for one code a minute and three an hour. Type `NEW` (or `BARU`) to enter other details.

Deletion runs by itself while the page is used. By hand or on a schedule:

```powershell
python manage.py purge
```

## Still for the business to do (code cannot)

- [ ] Fill in real contact details; have the notice and the Bahasa Malaysia wording reviewed.
- [ ] Decide `LOG_DAYS` and `CONSENT_DAYS`. The values given are examples, not legal periods.
- [ ] Write the security policy (reg 6).
- [ ] Check Google's and the AI provider's data terms, and keep the transfer record below (Cross Border Personal Data
      Transfer Guidelines, section 16).
- [ ] Data breach plan (s.12B): tell the Commissioner as soon as practicable, and affected people without unnecessary
      delay if significant harm is likely. Law-firm summaries of the 2025 guideline say 72 hours: check it.
- [ ] Check whether you need a data protection officer (s.12A) and registration (s.13, s.14).
- [ ] Do a data protection impact assessment if the 2026 guideline's thresholds apply to you.
- [ ] Handle access, correction and deletion requests that arrive by e-mail or phone.
- [ ] Before opening to the public: HTTPS, a protected order database instead of `orders.json`, backups.

### Transfer record

| Receiver | Country | Data sent | Purpose | Basis | Company no. and contact |
|---|---|---|---|---|---|
| Google (Gmail) | | E-mail address, code | Verify the customer | Contract, s.129(3)(b) | |
| AI provider | | Redacted question, order facts without name or e-mail | Answer questions | Consent, s.129(3)(a) | |

## Limits

- Anyone who can read the customer's e-mail can see the order.
- A refresh of the page starts a new chat.
- Customer order-chat redaction masks common identifier patterns but does not detect names or addresses written in
  words. The LangGraph assistant uses the separate heuristic redactor; neither approach guarantees detection of every
  personal detail.
- The order number and tracking number do go to the AI after consent.
- Rate limits are per e-mail address and overall, not per visitor.
- No traces are sent to Langfuse.

## Submission evaluation

The supplied evaluation files and 20 test questions are kept under `evaluation/`. The evaluator is not integrated with
this project yet: it expects `backend/desk.py`, `backend/graph.py` and `backend/harness.py`, which this root-level
application does not provide. Do not report its results as a completed evaluation until an adapter is implemented and
the real-model run is performed.

## License

This project uses the MIT License.

## Your existing agent has a related gap

`lookup` in your `graph.py` returns **any** order whose number is typed, whoever it belongs to. This chat does not use
that step, but your staff app does. To close it, add after the `tools.find_order(...)` line:

```python
    if order and order["customer_email"].lower() != state["customer_email"].strip().lower():
        return {"order": None, "log": ["That order belongs to another e-mail address: its details stay hidden."]}
```

## Sources (read 1 December 2026)

- [Act 709, reprint as at 15 September 2026](https://lom.agc.gov.my/ilims/upload/portal/akta/outputaktap/3301061_BI/Act%20709%20(Reprint%202026).pdf)
- [Personal Data Protection Regulations 2013](https://www.pdp.gov.my/wp-content/uploads/2024/06/PERATURAN-PERLINDUGAN-DATA-PERIBADI-2013.pdf)
- [Cross Border Personal Data Transfer Guidelines, 2025](https://www.pdp.gov.my/wp-content/uploads/2025/08/GP_CBPDT_EN-1.pdf)
- [Data Protection by Design guideline, 2026](https://www.pdp.gov.my/ppdpv1/wp-content/uploads/2026/04/Data-Protection-By-Design-Guideline-DpbD.pdf)
- [Data Protection Impact Assessment guideline, 2026](https://www.pdp.gov.my/ppdpv1/wp-content/uploads/2026/04/Data-Protection-Impact-Assessment-Guideline-DPIA.pdf)
- [Breach notification, law-firm summary](https://cms.law/en/sgp/legal-updates/new-guidelines-on-mandatory-breach-notifications-under-malaysia-s-personal-data-protection-act-2010) (the guideline itself was not read)
