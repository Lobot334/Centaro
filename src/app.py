"""
Centaro - Streamlit entry point.

Start: streamlit run src/app.py
Seiten liegen in src/views/, Berechnungen in analysis.py, Daten in db.py.
"""
import sys
import tempfile
from pathlib import Path

# Pfad-Hack damit die App auch ohne Installation läuft
sys.path.insert(0, str(Path(__file__).parent))

import streamlit as st

st.set_page_config(
    page_title="Centaro",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

import db as DB
import theme as T
from parser import parse_pdf
from views import common, uebersicht, bafoeg, monatsvergleich, transaktionen, verwaltung

DB.init_db()
T.apply()

# ---- Sidebar: Branding + globaler Upload ----
with st.sidebar:
    st.markdown(
        '<div style="font-family:\'Chakra Petch\',sans-serif;font-size:1.35rem;'
        'font-weight:700;letter-spacing:.06em;color:#ece9f7;'
        'text-shadow:0 0 14px rgba(0,229,255,.45);padding:4px 0 0 0;">'
        'CENTARO</div>'
        '<div style="color:#6f6a8a;font-size:.75rem;letter-spacing:.14em;'
        'text-transform:uppercase;margin-bottom:6px;">Sparkasse · BAföG · Budget</div>',
        unsafe_allow_html=True,
    )

pages = st.navigation([
    st.Page(uebersicht.render, title="Übersicht", icon=":material/dashboard:",
            default=True),
    st.Page(bafoeg.render, title="BAföG", icon=":material/school:", url_path="bafoeg"),
    st.Page(monatsvergleich.render, title="Monatsvergleich",
            icon=":material/monitoring:", url_path="vergleich"),
    st.Page(transaktionen.render, title="Transaktionen",
            icon=":material/receipt_long:", url_path="transaktionen"),
    st.Page(verwaltung.render, title="Verwaltung", icon=":material/settings:",
            url_path="verwaltung"),
])

with st.sidebar:
    st.divider()
    uploaded = st.file_uploader(
        "Kontoauszug (PDF)", type=["pdf"], accept_multiple_files=True,
        help="Sparkasse Druckansicht. Duplikate werden automatisch übersprungen.",
        key="sidebar_upload",
    )
    if uploaded:
        for up in uploaded:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(up.getbuffer())
                tmp_path = tmp.name
            try:
                txs = parse_pdf(tmp_path)
                neu, skip = DB.upsert_transactions(txs, source_pdf=up.name)
                if neu:
                    st.success(f"{up.name}: {neu} neu, {skip} bekannt")
                    common.refresh()
                else:
                    st.info(f"{up.name}: nichts Neues ({skip} bekannt)")
            except (ValueError, KeyError, OSError) as e:
                st.error(f"{up.name}: {e}")
            finally:
                Path(tmp_path).unlink(missing_ok=True)

    df_info = common.get_df()
    if not df_info.empty:
        st.caption(f"{len(df_info)} Buchungen · "
                   f"Datenstand {common.datenstand(df_info)}")

pages.run()
