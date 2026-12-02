import streamlit as st

st.set_page_config(page_title="Support Desk Agent", page_icon=":ledger:")
st.title("Staff access has moved")
st.info("Sign in through the shared customer login page. Staff accounts are redirected to the agent work desk.")
st.code("streamlit run order_app.py --server.port 8614 --server.address 127.0.0.1", language="powershell")
