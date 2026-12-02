import streamlit as st

st.set_page_config(page_title="Staff agent work desk", page_icon=":ledger:", layout="wide")

import accounts
import staff_desk

state = st.session_state
if not state.get("email") or not accounts.session_active(state.get("login"), state.email):
    st.error("Please log in first.")
    st.switch_page("order_app.py")
    st.stop()

if accounts.account_role(state.email) != "emp":
    st.error("This page is for staff accounts only.")
    st.switch_page("order_app.py")
    st.stop()

staff_desk.render()
