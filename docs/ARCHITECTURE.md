# System architecture

## Deployment overview

This project is a single Streamlit application, not a separately deployed frontend and backend. The browser connects
to the Streamlit server over HTTPS. Streamlit renders the customer interface in `order_app.py` and the authenticated
staff route in `pages/staff_agent.py`; application modules in the project root handle authentication, privacy,
database access, chat, tickets, and staff workflows.

```mermaid
flowchart LR
    Browser[Customer or staff browser]
    Streamlit[Streamlit HTTPS server]
    CustomerUI[order_app.py<br/>customer login and workspace]
    StaffUI[pages/staff_agent.py<br/>staff_desk.py]
    Services[Application modules<br/>accounts, privacy, chat, tickets]
    Agent[graph.py<br/>LangGraph support agent]
    PostgreSQL[(PostgreSQL)]
    Fixtures[data/<br/>orders.json<br/>sample_tickets.json<br/>knowledge_base.md]
    Model[Configured model provider]
    Gmail[Gmail SMTP]
    Langfuse[Langfuse tracing<br/>when configured]
    Static[static/customer-background.jpg]

    Browser <--> Streamlit
    Streamlit --> CustomerUI
    Streamlit --> StaffUI
    CustomerUI --> Services
    StaffUI --> Services
    StaffUI --> Agent
    Services <--> PostgreSQL
    Agent --> Fixtures
    Agent --> Model
    Agent --> Gmail
    Agent -. callbacks .-> Langfuse
    CustomerUI --> Static
    Services --> Gmail
    CustomerUI --> Model
```

`app.py` is a small legacy information page. Run the shared login using `order_app.py`. `.streamlit/config.toml`
contains the local HTTPS and theme settings; `make_cert.py` generates a development certificate and private key on
the machine running the app.

## Customer workflow

```mermaid
flowchart TD
    Start([Open order_app.py]) --> Notice[Read privacy notice and choose language]
    Notice --> Auth[Create account, log in, or reset password]
    Auth --> Role{Account role}
    Role -->|emp| Staff[Open staff work desk]
    Role -->|customer| Verify[Enter order details and verify e-mail code]
    Verify --> Order[View verified order]
    Order --> Consent{AI consent recorded?}
    Consent -->|yes| Redact[Redact customer question]
    Redact --> AI[Ask configured model about verified order]
    AI --> Answer[Show answer and order facts]
    Consent -->|no| Records[Show order information without AI]
    Order --> Ticket[Optionally submit support ticket]
    Ticket --> DB[(PostgreSQL customer_tickets)]
    DB --> Staff
    Staff --> Reply[Staff records reply or escalation]
    Reply --> DB
    DB --> History[Customer views ticket history]
```

Account sign-up and password reset codes or links, as well as agent e-mail replies, are sent through Gmail SMTP.
Customer support tickets and staff replies are stored in PostgreSQL and shown in the account's ticket history.
Customer chat messages are held for the active Streamlit session only and are not written as chat history to the
database.

## Staff-agent workflow

```mermaid
flowchart TD
    Start([Staff submits a case]) --> Triage[Triage redacted ticket with model]
    Triage --> Lookup[Look up order and local policy]
    Lookup --> Draft[Draft reply using redacted ticket and order facts]
    Draft --> Risk[Check legal, urgency, sentiment, refund, and policy risks]
    Risk -->|No flagged risk| Send[Send reply by Gmail]
    Risk -->|Flagged risk| Review[Pause for human review]
    Review -->|Approve or edit| Send
    Review -->|Reject| Escalate[Escalate; do not send a reply]
    Send --> End([Complete])
    Escalate --> End
```

The staff case graph is built in `graph.py` and orchestrated by `staff_desk.py`. LangGraph uses an in-memory
checkpointer for the case contents; `staff_work` persists workflow status and dashboard counts, but a pending graph
review cannot be resumed after the server process restarts. Customer-submitted support tickets use a separate,
database-backed workflow.

## Component and file guide

| Area | Files | Responsibility |
|---|---|---|
| Customer UI | `order_app.py` | Shared login, account flows, order view, customer chat, support tickets and account settings |
| Staff UI | `pages/staff_agent.py`, `staff_desk.py`, `app.py` | Staff access check, work desk, queues, ticket history and dashboard |
| Accounts and privacy | `accounts.py`, `privacy.py`, `redaction.py`, `verify.py` | Password hashing, login sessions, consent, privacy records, redaction and e-mail verification |
| Chat and agent | `chat.py`, `graph.py`, `tools.py` | Customer order chat, LangGraph staff workflow, order facts and policy lookup |
| Data and persistence | `db.py`, `schema.sql`, `customer_tickets.py`, `staff_work.py` | PostgreSQL connection, schema, customer tickets and staff metrics |
| Integrations | `gmail_tool.py`, `tracing.py` | Gmail SMTP and Langfuse callback integration |
| Local fixtures and assets | `data/`, `static/` | Sample orders, sample staff tickets, policy text and customer-page background |
| Setup and validation | `manage.py`, `make_cert.py`, `tests/`, `evaluation/` | Database/account commands, local HTTPS certificate, focused tests and supplied evaluation files |

## Data boundaries and security

| Data | Location and handling |
|---|---|
| Account e-mail | Stored as a keyed HMAC fingerprint in the account database; the account name is stored as supplied |
| Password and login token | Password is stored as a scrypt hash; login-session tokens are stored as hashes |
| Customer support ticket | Message, subject, order reference and staff response are stored in PostgreSQL; retention/deletion is handled by the privacy module |
| Consent and security records | Notice version, language, consent choices, timestamps and access events are stored in PostgreSQL |
| Sample orders and policies | Read from local JSON and Markdown files under `data/`; these are fixtures, not a production order service |
| Customer AI chat | Requires an order that the customer verified and recorded consent; question text is redacted before the model call |
| Staff-agent model request | Ticket and order facts are redacted before model prompts; order/tracking identifiers may be restored in the generated draft for staff review |
| E-mail | Gmail SMTP sends account codes, password-reset links and staff-agent replies |
| Agent traces | `tracing.py` wires a Langfuse callback into staff-agent runs. Review what the callback records and use only an approved, trusted Langfuse instance; do not assume traces are local or contain no personal data. |

The redactors use heuristics and patterns; they cannot guarantee that every personal detail is detected. Do not send
real customer data to an external model or tracing service without an approved privacy and data-transfer review.
`.env` and certificate private keys are local secrets and must not be committed. The self-signed HTTPS certificate is
for development only.

## Known limitations

- The order and policy data are local sample files; the application is not connected to a production order system.
- Staff-agent case contents are kept in an in-memory LangGraph checkpointer and are lost on process restart.
- The staff-agent order lookup currently uses the order identifier without enforcing that it belongs to the submitted
  customer e-mail. Do not use this workflow with real customer orders until that ownership check is fixed.
- The supplied evaluation runner expects `backend/desk.py`, `backend/graph.py` and `backend/harness.py`; it is not
  currently compatible with this root-level application. No real-model evaluation result is claimed.
