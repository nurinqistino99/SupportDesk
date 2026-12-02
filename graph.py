"""
This is where we are going to build our langgraph state for the customer support agent workflow. 

Overview of the process we will build: 

START -> triage -> lookup -> policy -> draft -> risk check ---> send -> END 
START -> triage -> lookup -> policy -> draft -> risk check ---> human review -> send -> END 
START -> triage -> lookup -> policy -> draft -> risk check ---> human review -> escalate -> END
"""

import os
import re
import uuid 
import operator
from dotenv import load_dotenv
from typing import Annotated, Literal, TypedDict 
from langgraph.types import Command, interrupt 
from langchain.chat_models import init_chat_model
from langgraph.graph import END,START,StateGraph
from langgraph.checkpoint.memory import InMemorySaver 
from pydantic import BaseModel, Field 

import tools
import gmail_tool
import redaction

load_dotenv()

REFUND_LIMIT_RM = 100 

NODE_TITLES = { 
    "triage": "Triage the ticket", "lookup": "Look up the order", "policy": "Find the policy", 
    "draft": "Draft a reply", "risk_check": "Check the risks", "human_review": "Human review", 
    "send":"Send the reply", "escalate": "Escalte to team lead",
}

def get_llm(): 
    return init_chat_model(
        model=os.environ["LLM_MODEL"],
        model_provider=os.environ["LLM_PROVIDER"],
    )

def _redact_for_model(text: str, orders: list[dict]) -> str:
    hidden = redaction.hide_numbers(text, orders)
    return redaction.redact(hidden, redaction.names_of(orders))

def _order_id_in_ticket(ticket: str, orders: list[dict]) -> str | None:
    matches = {
        order["order_id"] for order in orders
        if re.search(rf"(?<![\w-]){re.escape(order['order_id'])}(?![\w-])", ticket, re.IGNORECASE)
    }
    return next(iter(matches)) if len(matches) == 1 else None

class SupportState(TypedDict, total=False): 
    ticket: str
    customer_email: str
    category: str
    urgency: str
    sentiment: str
    summary: str
    refund_requested: bool 
    order_id: str 
    order: dict
    policy: str
    draft: str
    risk_reasons: list[str]
    needs_human: bool
    decision: str
    final_reply: str
    delivery: str
    log: Annotated[list[str], operator.add]

class Triage(BaseModel): 
    category: Literal["shipping", "refund", "product_issue", "account","legal","other"]
    urgency: Literal["low","medium","high"]
    sentiment: Literal["positive", "neutral", "negative", "angry"]
    order_id: str | None = Field(default=None, description="The order number such as RG-1003 if the customer wrote one, otherwise null")
    refund_requested: bool = Field(description="True only if the customer asks for money back")
    summary: str = Field(description="One short sentence: What the customer wants")

def triage(state:SupportState): 
    orders = tools.all_orders()
    order_id = _order_id_in_ticket(state["ticket"], orders)
    ticket = _redact_for_model(state["ticket"], orders)
    try: 
        result = get_llm().with_structured_output(Triage).invoke(
            "You will triage customer-support ticket for an oline electronics shop. Classify this ticker.\n\n"
            f"Ticket: \n{ticket}")
        info= result.model_dump()
    except Exception as err: 
        info={"category":"other", "urgency":"medium","sentiment":"neutral", "order_id":order_id, 
              "refund_requested":False, "summary":"(triage failed, a person must read this ticket)"}
        return {**info, "log":[f"Triage failed ({type(err).__name__}); sent to a person."]}
    info["order_id"] = order_id
    return {**info, "log":[f"Category {info['category']},urgency {info['urgency']}, sentiment {info['sentiment']}."]}

def lookup(state: SupportState): 
    order = tools.find_order(state.get("order_id"), state.get("customer_email"))
    return {"order":order, "log": [tools.describe_order(order)]}

def policy(state: SupportState): 
    text = tools.search_policy(state["category"], state["ticket"])
    return {"policy": text, "log": ["Policy found. " if text else "No policy text matches this ticket."]}

def draft(state: SupportState):
    order = state.get("order")
    orders = [order] if order else []
    ticket = _redact_for_model(state["ticket"], orders)
    facts = _redact_for_model(tools.describe_order(order), orders)
    reply = get_llm().invoke(
        "You are a polite support agent for Riverside Gadgets, an online gadgets shop in Malaysia (prices always in RM).\n"
        "Write a reply e-mail of 80-120 words. Rules: \n"
        "-use ONLY the order facts and the policy below. Never invent facts, dates, tracking number or promises.\n"
        "-You may approve a refund ONLY IF the policy allows it for the amount and the order is still inside the return window.\n"
        "-Do not ask for anything that the ticket or the order facts already contain. Ask only for the missing info needed.\n"
        "-If the ticket mentions a lawyer, legal action or a chargeback, DO NOT argue and DO NOT promise anything: Say a team will contact them for assistance.\n"
        "- Start the e-mail with exactly: Hi there,\n"
        "- Sign off 'Riverside Gadgets Support'.\n\n"
        f"Ticket:\n{ticket}\n\n What the customer wants: {state['summary']}\n\n"
        f"Order facts:\n{facts}\n\nPolicy:\n{state['policy'] or '(none)'}")
    draft_text = redaction.show_numbers(reply.content.strip(), orders)
    return {"draft": draft_text, "log":["Reply drafted."]}

def risk_check(state: SupportState): 
    reasons=[]
    text = state['ticket'].lower()
    order = state.get('order')
    if any(word in text for word in tools.LEGAL_WORDS): 
        reasons.append("Legal or chargeback threat")
    if state['sentiment'] =="angry": 
        reasons.append("Angry customer")
    if state['urgency']=="high": 
        reasons.append("High urgency")
    if state['refund_requested'] and order is None: 
        reasons.append("Refund requested but no matching order")
    if state['refund_requested'] and order and order['amount_rm'] > REFUND_LIMIT_RM: 
        reasons.append(f"Refund of RM {order['amount_rm']:.2f} is above the RM {REFUND_LIMIT_RM} agent limit")
    if not state['policy']: 
        reasons.append("Non policy text found for this question")
    return {"risk_reasons": reasons, "needs_human": bool(reasons),
            "log": [("Human review needed: " + "; ".join(reasons)) if reasons else "No risk found: the reply can go out automatically."]}

def human_review(state: SupportState): 
    answer = interrupt({"ticket": state['ticket'], "draft":state['draft'], "reasons": state['risk_reasons']})
    if answer['action']=="reject": 
        return {"decision":"rejected", "log": [f"Person incharge rejected the draft. Note: {answer.get('note') or '-'}"]}
    text = (answer.get("text") or state['draft']).strip()
    edited = text != state['draft'].strip()
    return {"decision": "edited" if edited else "approved", "final_reply":text,
            "log": ["Person edited the reply." if edited else "Person approved the reply."]}

def send(state: SupportState):
    reply = state.get("final_reply") or state['draft']
    order = state.get("order")
    subject = "Your support request" + (f" - order {order['order_id']}" if order else "")
    delivery = gmail_tool.send_email(state['customer_email'], subject, reply)
    return {"final_reply": reply, "decision": state.get('decision') or "auto", "delivery": delivery, "log": [delivery]}

def escalate(state: SupportState): 
    return {"final_reply": "", "log": ["Case escalated to a team lead. No reply was sent."]}

def after_risk_check(state: SupportState): 
    return "human_review" if state['needs_human'] else "send"

def after_review(state: SupportState):
    return "escalate" if state['decision']=="rejected" else "send"

def build_graph():
    builder = StateGraph(SupportState) 
    for name, function in [("triage", triage), ("lookup", lookup), ("policy", policy), ("draft",draft),
                           ("risk_check", risk_check), ("human_review", human_review), ("send", send), ("escalate",escalate)]: 
        builder.add_node(name, function)
    builder.add_edge(START, "triage")
    builder.add_edge("triage", "lookup")
    builder.add_edge("lookup","policy")
    builder.add_edge("policy","draft")
    builder.add_edge("draft", "risk_check")
    builder.add_conditional_edges("risk_check", after_risk_check, ["human_review", "send"])
    builder.add_conditional_edges("human_review", after_review, ["send", "escalate"])
    builder.add_edge("send", END)
    builder.add_edge("escalate", END)
    return builder.compile(checkpointer=InMemorySaver())

def new_thread_id(): 
    return uuid.uuid4().hex

def _config(thread_id:str): 
    return {"configurable": {"thread_id": thread_id}}

def start_case(graph, thread_id:str,ticket:str,email:str):
    yield from graph.stream({"ticket":ticket, "customer_email": email, "log": []}, _config(thread_id), stream_mode="updates")

def resume_case(graph, thread_id:str, answer: dict):
    yield from graph.stream(Command(resume=answer), _config(thread_id), stream_mode="updates")

def case_state(graph, thread_id:str): 
    return graph.get_state(_config(thread_id)).values 

def pending_review(graph, thread_id:str): 
    for task in graph.get_state(_config(thread_id)).tasks: 
        if task.interrupts: 
            return task.interrupts[0].value
    return None




















