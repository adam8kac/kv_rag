"""Ecompany portal (Streamlit). Run from this folder: `streamlit run app.py`.

Pages: chat.py (Assistant) and documents.py (document library).
"""

import streamlit as st

from common import BOT_AVATAR

chat = st.Page("chat.py", title="Assistant", icon=":material/chat:", default=True)
documents = st.Page("documents.py", title="Documents", icon=":material/upload_file:")
page = st.navigation([chat, documents])

# One layout per page, set once per run (switching it mid-run makes the page jump).
st.set_page_config(
    page_title="Ecompany Assistant",
    page_icon=BOT_AVATAR,
    layout="wide" if page.url_path == documents.url_path else "centered",
)
page.run()
