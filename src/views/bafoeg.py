"""BAföG — Rückzahlung, Rücklage, Projektion bis Studienende."""
import streamlit as st
import plotly.graph_objects as go

import analysis as A
import theme as T
from views import common


def render():
    df = common.require_data()
    cfg = common.get_cfg()
    s = A.bafoeg_stats(df, cfg)

    st.title("BAföG")

    # ---- Hero: Was fehlt noch in der Rücklage? ----
    if s.luecke > 0.01:
        T.hero(
            "Noch nicht beiseite gelegt",
            T.eur0(s.luecke),
            f"Liegt noch auf dem Girokonto statt auf dem Tagesgeldkonto — "
            f"das sind {s.luecke / cfg.bafoeg_rate:.1f} Raten à {T.eur(cfg.bafoeg_rate)}.",
        )
    else:
        T.hero(
            "Rücklage komplett",
            "Alles beiseite gelegt ✓",
            "Deine Rücklage deckt die zurückzuzahlende Hälfte des bisher erhaltenen BAföG.",
        )
    soll = max(s.darlehen_bisher, 0.01)
    T.neon_bar(s.ruecklage_ist / soll,
               f"Rücklage: {T.eur0(s.ruecklage_ist)} ({s.ruecklage_raten} Raten)",
               f"Soll: {T.eur0(s.darlehen_bisher)} ({s.raten_erhalten} Raten × {T.eur(cfg.bafoeg_rate)})")
    st.write("")

    # ---- KPI-Zeile ----
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("BAföG erhalten", T.eur0(s.erhalten),
              delta=f"{s.raten_erhalten} Monatsraten", delta_color="off",
              help="Netto: alle Zahlungen der Landesoberkasse, "
                   "Rücküberweisungen gegengerechnet.")
    c2.metric("Davon Darlehen (50 %)", T.eur0(s.darlehen_bisher),
              help="Die Hälfte des BAföG ist ein zinsloses Darlehen und "
                   "muss zurückgezahlt werden.")
    c3.metric("Beiseite gelegt", T.eur0(s.ruecklage_ist),
              delta=f"{s.ruecklage_raten} Raten auf Tagesgeld", delta_color="off",
              help="Erkannt: Überweisungen ans eigene Konto über ein "
                   "Vielfaches von " + T.eur(cfg.bafoeg_rate) + ".")
    c4.metric("Kommt noch", T.eur0(s.erwartet_zukunft),
              delta=f"{s.monate_verbleibend} Monate bis {s.foerder_ende.strftime('%m/%Y')}",
              delta_color="off",
              help=f"Bei {cfg.semester_anzahl} Semestern Förderung "
                   f"({cfg.foerder_monate} Monate ab {cfg.studienstart.strftime('%d.%m.%Y')}).")

    st.write("")

    # ---- Projektion ----
    with st.container(border=True):
        st.subheader("Projektion bis Studienende")
        p1, p2, p3 = st.columns(3)
        p1.metric("BAföG gesamt (projiziert)", T.eur0(s.gesamt_projektion),
                  help="Bisher erhalten + erwartete Monatsraten bis Förderende.")
        p2.metric("Darlehenshälfte davon", T.eur0(s.darlehen_projektion))
        p3.metric("Tatsächlich zurückzuzahlen", T.eur0(s.darlehen_gedeckelt),
                  delta="gesetzlich gedeckelt" if s.darlehen_projektion > A.BAFOEG_DECKEL else None,
                  delta_color="off")
        if s.darlehen_projektion > A.BAFOEG_DECKEL:
            st.success(
                f"Gute Nachricht: Die BAföG-Rückzahlung ist gesetzlich auf "
                f"**{T.eur0(A.BAFOEG_DECKEL)}** gedeckelt (§ 18 BAföG, 77 Raten à 130 €). "
                f"Rechnerisch wären es {T.eur0(s.darlehen_projektion)} — den Rest erlässt dir der Staat. "
                f"Sobald deine Rücklage {T.eur0(A.BAFOEG_DECKEL)} erreicht, ist die "
                f"Rückzahlung komplett gedeckt."
            )
            T.neon_bar(s.ruecklage_ist / A.BAFOEG_DECKEL,
                       f"Rücklage: {T.eur0(s.ruecklage_ist)}",
                       f"Deckel: {T.eur0(A.BAFOEG_DECKEL)}")

    # ---- Verlauf: Soll vs Ist ----
    with st.container(border=True):
        st.subheader("Rücklage im Zeitverlauf")
        tl = A.bafoeg_timeline(df)
        tl = tl[tl["soll"] > 0]
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=tl["monat_label"], y=tl["soll"], name="Soll (½ des Erhaltenen)",
            mode="lines", line=dict(color=T.C_SALDO, width=2),
            hovertemplate="%{x}<br>Soll: %{y:,.2f} €<extra></extra>"))
        fig.add_trace(go.Scatter(
            x=tl["monat_label"], y=tl["ist"], name="Ist (Tagesgeld)",
            mode="lines+markers", line=dict(color=T.C_INCOME, width=2),
            marker=dict(size=8), fill="tozeroy",
            fillcolor="rgba(0,162,184,0.12)",
            hovertemplate="%{x}<br>Rücklage: %{y:,.2f} €<extra></extra>"))
        fig.update_layout(height=340, yaxis_title="EUR kumuliert")
        st.plotly_chart(fig, width="stretch")

    # ---- Budget-Check ----
    with st.container(border=True):
        st.subheader("Lebst du von der freien Hälfte?")
        st.caption(
            f"Freies Budget pro Monat: {T.eur(cfg.bafoeg_monat - cfg.bafoeg_rate)} "
            f"geschenkte BAföG-Hälfte + {T.eur(cfg.kindergeld_monat)} Kindergeld "
            f"+ variable Einnahmen (z. B. Nebenjob). "
            "Was darüber liegt, frisst die Rücklage an."
        )
        bc = A.budget_check(df, cfg)
        bcc = bc[bc["complete"]].copy()
        if bcc.empty:
            st.info("Noch kein vollständiger Monat seit Studienstart.")
        else:
            colors = [T.C_GOOD if v >= 0 else T.C_BAD for v in bcc["saldo"]]
            fig = go.Figure()
            fig.add_bar(x=bcc["monat_label"], y=bcc["saldo"], name="Monats-Saldo",
                        marker_color=colors,
                        hovertemplate="%{x}<br>Saldo: %{y:,.2f} €<extra></extra>")
            fig.add_trace(go.Scatter(
                x=bcc["monat_label"], y=bcc["saldo_kum"], name="Kumuliert",
                mode="lines+markers", line=dict(color=T.C_ACCENT, width=2),
                marker=dict(size=8),
                hovertemplate="%{x}<br>Kumuliert: %{y:,.2f} €<extra></extra>"))
            fig.update_layout(height=320, yaxis_title="EUR")
            st.plotly_chart(fig, width="stretch")

            kum = bcc["saldo_kum"].iloc[-1]
            if kum >= 0:
                st.markdown(f"Seit Studienstart bist du kumuliert "
                            f"<span class='cp-pos'>{T.signed_eur(kum)}</span> unter Budget — "
                            f"die Rücklage bleibt unangetastet.", unsafe_allow_html=True)
            else:
                st.markdown(
                    f"Seit Studienstart hast du kumuliert "
                    f"<span class='cp-neg'>{T.eur0(-kum)}</span> mehr ausgegeben als frei verfügbar war "
                    f"(inkl. ETF-Sparplan). Dieses Geld fehlt am Ende in der Rücklage bzw. "
                    f"musst du aus anderen Quellen zurückzahlen.", unsafe_allow_html=True)

    # ---- Erkannte Rücklage-Transfers ----
    with st.container(border=True):
        st.subheader("Erkannte Rücklage-Transfers")
        st.caption("Überweisungen ans eigene Konto über ein Vielfaches von "
                   + T.eur(cfg.bafoeg_rate) +
                   ". Falsch erkannt? Auf der Transaktionen-Seite umkategorisieren.")
        tr = s.transfers
        if tr is None or tr.empty:
            st.info("Noch keine Rücklage-Transfers gefunden.")
        else:
            show = tr[["buchung", "amount", "verwendungszweck"]].copy()
            show["raten"] = (show["amount"].abs() / cfg.bafoeg_rate).round().astype(int)
            show.columns = ["Datum", "Betrag", "Verwendungszweck", "Raten"]
            st.dataframe(
                show,
                column_config={
                    "Betrag": st.column_config.NumberColumn(format="%.2f €"),
                    "Raten": st.column_config.NumberColumn(format="%d ×"),
                    "Verwendungszweck": st.column_config.TextColumn(width="large"),
                },
                hide_index=True, width="stretch")

    with st.expander("Wie wird gerechnet?"):
        st.markdown(f"""
- **Erhalten:** alle Gutschriften der Landesoberkasse (Kategorie *BAföG*), netto.
- **Darlehen:** genau die Hälfte davon ist zurückzuzahlen — pro Monatsrate von
  {T.eur(cfg.bafoeg_monat)} also {T.eur(cfg.bafoeg_rate)}.
- **Rücklage:** jede Überweisung an dein eigenes Konto über ein Vielfaches von
  {T.eur(cfg.bafoeg_rate)} zählt als beiseite gelegt (Nachholen mehrerer Raten
  in einer Überweisung wird erkannt).
- **Projektion:** {cfg.semester_anzahl} Semester = {cfg.foerder_monate} Fördermonate ab
  {cfg.studienstart.strftime('%d.%m.%Y')} → letzter Fördermonat
  {s.foerder_ende.strftime('%B %Y')}. Erwartete Zukunft = verbleibende Monate × {T.eur(cfg.bafoeg_monat)}.
- **Deckel:** unabhängig von der Summe sind maximal {T.eur0(A.BAFOEG_DECKEL)}
  zurückzuzahlen (§ 18 BAföG).

Studienstart, Semesterzahl und Beträge kannst du unter **Verwaltung → Einstellungen** ändern.
""")
