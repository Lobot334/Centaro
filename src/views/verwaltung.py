"""Verwaltung — PDF-Import, Regeln, Kategorien, Einstellungen."""
import tempfile
from pathlib import Path

import streamlit as st
import pandas as pd

import db as DB
import theme as T
from views import common
from parser import parse_pdf

GRUPPEN = ["Einnahmen fix", "Einnahmen variabel", "Ausgaben fix",
           "Ausgaben variabel", "Sparen", "Einmalig", "Transfers"]


def render():
    st.title("Verwaltung")

    tab_import, tab_regeln, tab_kategorien, tab_settings = st.tabs(
        ["PDF-Import", "Regeln", "Kategorien", "Einstellungen"])

    with tab_import:
        _import_tab()
    with tab_regeln:
        _regeln_tab()
    with tab_kategorien:
        _kategorien_tab()
    with tab_settings:
        _settings_tab()


# ---------- Import ----------

def _import_tab():
    st.subheader("Kontoauszug importieren")
    st.caption("Sparkasse, Druckansicht-PDF. Duplikate werden über einen "
               "Hash erkannt — dieselbe Datei mehrfach hochladen ist harmlos.")
    uploads = st.file_uploader(
        "PDF(s) hierher ziehen", type=["pdf"], accept_multiple_files=True,
        key="verwaltung_upload")
    if uploads:
        for up in uploads:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(up.getbuffer())
                tmp_path = tmp.name
            try:
                txs = parse_pdf(tmp_path)
                neu, skip = DB.upsert_transactions(txs, source_pdf=up.name)
                common.refresh()
                st.success(f"**{up.name}**: {neu} neue Buchungen, {skip} bereits vorhanden.")
            except (ValueError, KeyError, OSError) as e:
                st.error(f"**{up.name}**: Fehler beim Parsen — {e}")
            finally:
                Path(tmp_path).unlink(missing_ok=True)

    hist = DB.get_import_history()
    if hist:
        st.markdown("**Bisherige Importe**")
        h = pd.DataFrame(hist)
        h.columns = ["Quelle", "Buchungen", "Importiert am"]
        st.dataframe(h, hide_index=True, width="stretch")


# ---------- Regeln ----------

def _regeln_tab():
    st.subheader("Kategorisierungs-Regeln")
    st.caption(
        "Höchste Priorität gewinnt, erste passende Regel weist die Kategorie zu. "
        "Empf./Verw. sind Regex (Groß/klein egal), Beträge in EUR (negativ = Ausgabe). "
        "Die Systemregel „BAföG-Rücklage“ (Vielfache der Rate ans eigene Konto) "
        "läuft immer vor diesen Regeln."
    )
    rules = DB.get_rules()
    rules_df = pd.DataFrame(rules)
    edited = st.data_editor(
        rules_df,
        column_config={
            "rule_id": st.column_config.NumberColumn("ID", disabled=True, width="small"),
            "rule_name": st.column_config.TextColumn("Name", width="medium"),
            "kategorie": st.column_config.SelectboxColumn(
                "Kategorie", options=[c["name"] for c in DB.get_categories()],
                width="medium"),
            "empf_pattern": st.column_config.TextColumn("Empf. Regex"),
            "verw_pattern": st.column_config.TextColumn("Verw. Regex"),
            "amount_min": st.column_config.NumberColumn("Min €", format="%.2f"),
            "amount_max": st.column_config.NumberColumn("Max €", format="%.2f"),
            "prioritaet": st.column_config.NumberColumn("Priorität", format="%d"),
            "aktiv": st.column_config.CheckboxColumn("Aktiv"),
        },
        hide_index=True, num_rows="dynamic", width="stretch",
        height=480, key="rules_editor")

    if st.button("Regeln speichern", type="primary"):
        edited_records = edited.to_dict("records")
        original_ids = {r["rule_id"] for r in rules}
        edited_ids = {r["rule_id"] for r in edited_records if pd.notna(r.get("rule_id"))}
        for rid in original_ids - edited_ids:
            DB.delete_rule(int(rid))
        for r in edited_records:
            rid = r.get("rule_id")
            fields = dict(
                rule_name=r.get("rule_name") or "Neue Regel",
                kategorie=r["kategorie"],
                empf_pattern=r.get("empf_pattern") or "",
                verw_pattern=r.get("verw_pattern") or "",
                amount_min=r["amount_min"] if pd.notna(r["amount_min"]) else None,
                amount_max=r["amount_max"] if pd.notna(r["amount_max"]) else None,
                prioritaet=int(r["prioritaet"]) if pd.notna(r["prioritaet"]) else 100,
            )
            if pd.notna(rid):
                DB.update_rule(int(rid), aktiv=int(bool(r["aktiv"])), **fields)
            else:
                DB.add_rule(**fields)
        common.refresh()
        st.success("Regeln gespeichert.")
        st.rerun()


# ---------- Kategorien ----------

def _kategorien_tab():
    st.subheader("Kategorien")
    st.caption(
        "Die **Gruppe** steuert die Auswertung: „Ausgaben fix/variabel“ zählen zum "
        "normalen Monats-Konsum. „Einmalig“, „Sparen“ und „Transfers“ werden aus den "
        "Monatsvergleichen herausgehalten."
    )
    cats = DB.get_categories()
    cats_df = pd.DataFrame(cats)[["name", "gruppe", "farbe"]]
    edited = st.data_editor(
        cats_df,
        column_config={
            "name": st.column_config.TextColumn("Name", width="medium"),
            "gruppe": st.column_config.SelectboxColumn("Gruppe", options=GRUPPEN,
                                                       width="medium"),
            "farbe": st.column_config.TextColumn("Farbe (Hex)", width="small"),
        },
        hide_index=True, num_rows="dynamic", width="stretch",
        height=560, key="cats_editor")

    if st.button("Kategorien speichern", type="primary"):
        known = {c["name"] for c in cats}
        for _, r in edited.iterrows():
            name = (r.get("name") or "").strip()
            if not name:
                continue
            gruppe = r.get("gruppe") or "Ausgaben variabel"
            farbe = (r.get("farbe") or "#8a8798").strip()
            if name in known:
                DB.update_category(name, gruppe, farbe)
            else:
                DB.add_category(name, gruppe, farbe)
        common.refresh()
        st.success("Kategorien gespeichert. (Löschen ist bewusst nicht möglich, "
                   "solange Regeln oder Buchungen darauf zeigen.)")
        st.rerun()


# ---------- Einstellungen ----------

def _settings_tab():
    st.subheader("Studium & BAföG")
    cfg = common.get_cfg()

    c1, c2, c3 = st.columns(3)
    with c1:
        studienstart = st.text_input(
            "Studienstart (TT.MM.JJJJ)",
            DB.get_setting("studienstart", "01.10.2025"),
            help="Ab hier zählen Fördermonate und Budget-Check.")
    with c2:
        semester = st.number_input("Semester gesamt", 1, 20,
                                   int(cfg.semester_anzahl))
    with c3:
        bafoeg = st.number_input("BAföG pro Monat (€)", 0.0, 2000.0,
                                 float(cfg.bafoeg_monat), step=5.0)

    c4, c5, c6 = st.columns(3)
    with c4:
        rate = st.number_input("Rücklage-Rate (€)", 0.0, 1000.0,
                               float(cfg.bafoeg_rate), step=0.5,
                               help="Die Hälfte der Monatsrate — Transfers über "
                                    "Vielfache davon gelten als Rücklage.")
    with c5:
        kindergeld = st.number_input("Kindergeld pro Monat (€)", 0.0, 500.0,
                                     float(cfg.kindergeld_monat), step=1.0)
    with c6:
        schwelle = st.number_input(
            "Großausgabe-Schwelle (€)", 0.0, 5000.0,
            float(DB.get_setting("grossausgabe_schwelle", "200")), step=10.0)

    eigenkonto = st.text_input(
        "Eigenes-Konto-Muster (Regex auf Empfänger)",
        DB.get_setting("eigenkonto_pattern", ""))

    if st.button("Einstellungen speichern", type="primary"):
        try:
            d, m, y = (int(x) for x in studienstart.strip().split("."))
            from datetime import date
            date(y, m, d)
        except (ValueError, TypeError):
            st.error("Studienstart bitte als TT.MM.JJJJ angeben, z. B. 01.10.2025.")
            return
        DB.set_setting("studienstart", studienstart.strip())
        DB.set_setting("semester_anzahl", str(int(semester)))
        DB.set_setting("bafoeg_monat", str(bafoeg))
        DB.set_setting("bafoeg_rate", str(rate))
        DB.set_setting("kindergeld_monat", str(kindergeld))
        DB.set_setting("grossausgabe_schwelle", str(schwelle))
        DB.set_setting("eigenkonto_pattern", eigenkonto.strip())
        common.refresh()
        st.success("Gespeichert — alle Seiten rechnen ab jetzt mit den neuen Werten.")
