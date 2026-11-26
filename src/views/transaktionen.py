"""Transaktionen — durchsuchen, prüfen, direkt in der Tabelle umkategorisieren."""
import streamlit as st
import pandas as pd

import db as DB
import theme as T
from views import common


def render():
    df = common.require_data()

    st.title("Transaktionen")

    alle_kategorien = [c["name"] for c in DB.get_categories()]

    # ---- Unkategorisiert-Hinweis ----
    n_sonstiges = int((df["kategorie"] == "Sonstiges").sum())
    if n_sonstiges:
        st.info(f"**{n_sonstiges} Buchungen** liegen in *Sonstiges*. "
                "Filter unten auf „Nur Sonstiges“ stellen und direkt in der "
                "Tabelle die richtige Kategorie wählen — oder unter "
                "**Verwaltung → Regeln** eine Regel anlegen, dann passiert es künftig automatisch.")

    # ---- Filterzeile ----
    f1, f2, f3, f4 = st.columns([1.6, 1.1, 1.1, 0.9])
    with f1:
        search = st.text_input("Suche", "", placeholder="Empfänger oder Verwendungszweck…")
    with f2:
        monate = st.multiselect(
            "Monate", options=sorted(df["monat_label"].unique(), reverse=True),
            format_func=common.monat_name, placeholder="Alle Monate")
    with f3:
        kats = st.multiselect("Kategorien", options=alle_kategorien,
                              placeholder="Alle Kategorien")
    with f4:
        nur_sonstiges = st.toggle("Nur Sonstiges")

    view = df.copy()
    if search:
        mask = (view["empfaenger"].str.contains(search, case=False, na=False)
                | view["verwendungszweck"].str.contains(search, case=False, na=False))
        view = view[mask]
    if monate:
        view = view[view["monat_label"].isin(monate)]
    if kats:
        view = view[view["kategorie"].isin(kats)]
    if nur_sonstiges:
        view = view[view["kategorie"] == "Sonstiges"]

    view = view.sort_values("buchung_date", ascending=False)
    st.caption(f"{len(view)} Buchungen · Summe {T.eur(view['amount'].sum())} · "
               "Kategorie direkt in der Tabelle ändern und unten speichern.")

    # ---- Editierbare Tabelle ----
    edit_df = view[["tx_id", "buchung", "empfaenger", "verwendungszweck",
                    "amount", "kategorie", "kategorie_source"]].reset_index(drop=True)
    edited = st.data_editor(
        edit_df,
        column_config={
            "tx_id": None,
            "buchung": st.column_config.TextColumn("Datum", disabled=True, width="small"),
            "empfaenger": st.column_config.TextColumn("Empfänger", disabled=True, width="medium"),
            "verwendungszweck": st.column_config.TextColumn("Verwendungszweck", disabled=True, width="large"),
            "amount": st.column_config.NumberColumn("Betrag", format="%.2f €", disabled=True),
            "kategorie": st.column_config.SelectboxColumn(
                "Kategorie", options=alle_kategorien, required=True, width="medium"),
            "kategorie_source": st.column_config.TextColumn("Quelle", disabled=True, width="small"),
        },
        hide_index=True, width="stretch", height=520,
        key="tx_editor")

    changed = edited[edited["kategorie"] != edit_df["kategorie"]]
    col_a, col_b = st.columns([1, 3])
    with col_a:
        if st.button(f"{len(changed)} Änderung(en) speichern", type="primary",
                     disabled=changed.empty):
            for _, row in changed.iterrows():
                DB.set_manual_category(row["tx_id"], row["kategorie"],
                                       note="manuell (Tabelle)")
            common.refresh()
            st.success(f"{len(changed)} Buchungen umkategorisiert.")
            st.rerun()
    with col_b:
        st.caption("Manuelle Zuordnungen haben immer Vorrang vor Regeln "
                   "(Quelle „manual“).")

    # ---- Overrides verwalten ----
    overrides = df[df["kategorie_source"] == "manual"]
    if not overrides.empty:
        with st.expander(f"Manuelle Zuordnungen ({len(overrides)})"):
            for _, r in overrides.sort_values("buchung_date", ascending=False).iterrows():
                c1, c2 = st.columns([5, 1])
                c1.markdown(
                    f"`{r['buchung']}` **{T.eur(r['amount'])}** "
                    f"{r['empfaenger'][:45]} → *{r['kategorie']}*")
                if c2.button("Zurücksetzen", key=f"reset_{r['tx_id']}"):
                    DB.clear_manual_category(r["tx_id"])
                    common.refresh()
                    st.rerun()
