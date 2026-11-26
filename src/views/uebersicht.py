"""Übersicht — das Cockpit: Wo stehe ich gerade?"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go

import analysis as A
import theme as T
from views import common


def _selected_point(event):
    """Erster angeklickter Punkt eines Plotly-Select-Events, sonst None."""
    try:
        points = event.selection.points
    except (AttributeError, KeyError):
        return None
    return points[0] if points else None


def _monat_from_x(x) -> str:
    """Plotly gibt auf Datums-Achsen '2025-11-01' zurück -> '2025-11'."""
    return str(x)[:7]


def _verlauf_panel(df, monat_label: str, art: str):
    """Buchungen hinter einem angeklickten Monatsverlauf-Balken.
    art: 'Einnahmen' (Gutschriften) oder 'Konsum' (Ausgaben)."""
    if art == "Einnahmen":
        d = df[(df["monat_label"] == monat_label)
               & df["gruppe"].isin(A.EINNAHME_GRUPPEN) & (df["amount"] > 0)]
    else:
        d = df[(df["monat_label"] == monat_label)
               & df["gruppe"].isin(A.KONSUM_GRUPPEN) & (df["amount"] < 0)]
    d = d.sort_values("buchung_date")

    with st.container(border=True):
        st.markdown(
            f'<div class="cp-eyebrow">Balken-Detail · {art} · '
            f'{common.monat_name(monat_label)}</div>', unsafe_allow_html=True)
        if d.empty:
            st.caption("Keine Buchungen hinter diesem Balken.")
            return
        show = d[["buchung", "empfaenger", "verwendungszweck", "amount", "kategorie"]].copy()
        show.columns = ["Datum", "Empfänger", "Verwendungszweck", "Betrag", "Kategorie"]
        st.dataframe(
            show,
            column_config={
                "Betrag": st.column_config.NumberColumn(format="%.2f €"),
                "Verwendungszweck": st.column_config.TextColumn(width="large"),
            },
            hide_index=True, width="stretch",
            height=min(400, 38 * len(show) + 40))
        extra = ""
        if art == "Einnahmen" and st.session_state.get("mit_kindergeld", True):
            extra = " (ohne die virtuellen 259 € Kindergeld — die stehen nicht im Kontoauszug)"
        st.caption(f"{len(d)} Buchungen · Summe {T.eur(d['amount'].sum())}{extra} · "
                   "Nochmal auf den Balken (oder ins Leere) klicken zum Schließen.")


def render():
    df = common.require_data()
    cfg = common.get_cfg()

    st.title("Übersicht")

    months = A.month_status(df)
    latest = months["monat_label"].iloc[-1]
    latest_complete = bool(months["complete"].iloc[-1])
    mit_kindergeld = st.session_state.get("mit_kindergeld", True)

    # ---- Hero: aktueller Monat vs Budget ----
    bc = A.budget_check(df, cfg)
    cur = bc[bc["monat_label"] == latest]
    monthly = A.monthly_by_gruppe(df)

    if not cur.empty:
        row = cur.iloc[0]
        verbraucht = row["verbraucht"]
        frei = row["frei"]
        pct = verbraucht / frei if frei > 0 else 1.0
        status = "vollständig" if latest_complete else f"läuft noch, Datenstand {common.datenstand(df)}"
        T.hero(
            f"{common.monat_name(latest)} · {status}",
            f"{T.eur0(verbraucht)} von {T.eur0(frei)} verbraucht",
            "Konsum + Sparplan gegen dein frei verfügbares Budget "
            f"(BAföG-Geschenkhälfte + Kindergeld + variable Einnahmen).",
        )
        T.neon_bar(pct, f"{pct * 100:.0f} % des Budgets",
                   T.signed_eur(row["saldo"]) + " übrig")
    st.write("")

    # ---- KPI-Zeile ----
    komplett = bc[bc["complete"]]
    n = max(len(komplett), 1)
    avg_konsum = -komplett["konsum"].mean() if not komplett.empty else 0.0
    kg = cfg.kindergeld_monat if mit_kindergeld else 0.0
    avg_einnahmen = (komplett["einnahmen"].mean() if not komplett.empty else 0.0) + kg
    stats = A.bafoeg_stats(df, cfg)
    puffer = komplett["saldo_kum"].iloc[-1] if not komplett.empty else 0.0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ø Einnahmen / Monat", T.eur0(avg_einnahmen),
              help="Durchschnitt der vollständigen Monate seit Studienstart, "
                   + ("inkl. 259 € Kindergeld (Tagesgeldkonto)." if mit_kindergeld
                      else "ohne Kindergeld."))
    c2.metric("Ø Konsum / Monat", T.eur0(avg_konsum),
              help="Ohne Einmaliges, Transfers und ETF-Sparplan.")
    c3.metric("BAföG-Rücklage fehlt", T.eur0(max(stats.luecke, 0)),
              delta=f"{stats.ruecklage_raten} von {stats.raten_erhalten} Raten beiseite",
              delta_color="off",
              help="Hälfte des erhaltenen BAföG minus das, was schon auf dem "
                   "Tagesgeldkonto liegt. Details auf der BAföG-Seite.")
    c4.metric("Budget-Saldo seit Studienstart", T.signed_eur(puffer),
              delta="unter Budget" if puffer >= 0 else "über Budget",
              delta_color="normal" if puffer >= 0 else "inverse",
              help="Kumulierte Differenz aus freiem Budget und Verbrauch "
                   "über alle vollständigen Monate.")

    st.toggle("Kindergeld (259 €/Monat, Tagesgeldkonto) einrechnen",
              key="mit_kindergeld", value=True)

    st.write("")

    # ---- Monatsverlauf: Einnahmen vs Konsum, Saldo-Linie ----
    with st.container(border=True):
        st.subheader("Monatsverlauf")
        scope = st.radio("Zeitraum", ["Seit Studienstart", "Letzte 12 Monate", "Alles"],
                         horizontal=True, label_visibility="collapsed")
        m = monthly.copy()
        if scope == "Seit Studienstart":
            m = m[m["monat_label"] >= cfg.studienstart.strftime("%Y-%m")]
        elif scope == "Letzte 12 Monate":
            m = m.tail(12)
        m = m.copy()
        m["einnahmen_plus"] = m["einnahmen"] + kg
        m["konsum_abs"] = -(m["konsum"])
        m["saldo"] = m["einnahmen_plus"] + m["konsum"]

        fig = go.Figure()
        fig.add_bar(x=m["monat_label"], y=m["einnahmen_plus"], name="Einnahmen",
                    marker_color=T.C_INCOME, customdata=["Einnahmen"] * len(m),
                    hovertemplate="%{x}<br>Einnahmen: %{y:,.2f} €<extra></extra>")
        fig.add_bar(x=m["monat_label"], y=-m["konsum_abs"], name="Konsum",
                    marker_color=T.C_EXPENSE, customdata=["Konsum"] * len(m),
                    hovertemplate="%{x}<br>Konsum: %{y:,.2f} €<extra></extra>")
        fig.add_trace(go.Scatter(
            x=m["monat_label"], y=m["saldo"], name="Saldo", mode="lines+markers",
            line=dict(color=T.C_SALDO, width=2), marker=dict(size=8),
            hovertemplate="%{x}<br>Saldo: %{y:,.2f} €<extra></extra>"))
        fig.update_layout(barmode="relative", height=380,
                          yaxis_title="EUR", xaxis_title=None)
        ev = st.plotly_chart(fig, width="stretch", key="drill_verlauf",
                             on_select="rerun", selection_mode="points")
        if mit_kindergeld:
            st.caption("Einnahmen inkl. 259 € Kindergeld pro Monat (Tagesgeldkonto). "
                       "Einmaliges und Transfers sind ausgeblendet. "
                       "Einnahmen- oder Konsum-Balken anklicken zeigt die Buchungen.")
        else:
            st.caption("Einmaliges und Transfers sind ausgeblendet. "
                       "Einnahmen- oder Konsum-Balken anklicken zeigt die Buchungen.")
        pt = _selected_point(ev)
        if pt and pt.get("x"):
            art = pt.get("customdata")
            art = art[0] if isinstance(art, (list, tuple)) else art
            if art in ("Einnahmen", "Konsum"):
                _verlauf_panel(df, _monat_from_x(pt["x"]), art)

    # ---- Einnahmen vs. Ausgaben als Linien (BAföG auf seine Monate verteilt) ----
    with st.container(border=True):
        st.subheader("Einnahmen vs. Ausgaben")
        c_scope, c_extra = st.columns([1, 1])
        with c_scope:
            scope2 = st.radio("Zeitraum", ["Seit Studienstart", "Letzte 12 Monate", "Alles"],
                              horizontal=True, label_visibility="collapsed",
                              key="scope_linien")
        with c_extra:
            extras = st.multiselect(
                "Zusätzlich als Ausgabe zählen", list(A.VERLAUF_EXTRAS),
                default=[], key="extras_linien", label_visibility="collapsed",
                placeholder="Zusätzlich als Ausgabe zählen …",
                help="Standard sind nur Konsum-Ausgaben (fix + variabel). "
                     "ETF-Sparplan, Einmaliges (Großausgaben/Eltern) und Transfers "
                     "(eigenes Konto, Bargeld, BAföG-Rücklage) verlassen zwar das "
                     "Girokonto, sind aber kein Konsum — hier zuschaltbar.")
        v = A.einnahmen_ausgaben_verlauf(
            df, cfg, mit_kindergeld, {A.VERLAUF_EXTRAS[e] for e in extras})
        if scope2 == "Seit Studienstart":
            v = v[v["monat_label"] >= cfg.studienstart.strftime("%Y-%m")]
        elif scope2 == "Letzte 12 Monate":
            v = v.tail(12)
        v = v.reset_index(drop=True)

        # Angebrochener letzter Monat wird gestrichelt fortgesetzt statt solide
        offen = len(v) > 1 and not bool(v["complete"].iloc[-1])
        voll = v.iloc[:-1] if offen else v

        fig = go.Figure()
        fig.add_hline(y=0, line_width=1, line_color="rgba(255,255,255,0.25)")
        for spalte, name, farbe, breite in (("einnahmen", "Einnahmen", T.C_INCOME, 2.5),
                                            ("ausgaben", "Ausgaben", T.C_EXPENSE, 2.5),
                                            ("saldo", "Saldo", T.C_ACCENT, 3)):
            fig.add_trace(go.Scatter(
                x=voll["monat_label"], y=voll[spalte], name=name,
                mode="lines+markers", line=dict(color=farbe, width=breite),
                marker=dict(size=7),
                hovertemplate=f"{name}: %{{y:,.2f}} €<extra></extra>"))
            if offen:
                fig.add_trace(go.Scatter(
                    x=v["monat_label"].iloc[-2:], y=v[spalte].iloc[-2:],
                    name=name, mode="lines+markers",
                    line=dict(color=farbe, width=breite, dash="dot"),
                    marker=dict(size=7), showlegend=False,
                    hovertemplate=f"{name}: %{{y:,.2f}} €<extra></extra>"))
        fig.update_layout(height=420, hovermode="x unified",
                          yaxis_title="EUR", xaxis_title=None)
        st.plotly_chart(fig, width="stretch")

        gezaehlt = " + ".join(["Konsum"] + extras)
        hinweis = ("Einnahmen positiv, Ausgaben negativ, der gelbe Saldo zeigt, was im "
                   "Monat überwiegt. Nachzahlungen sind auf die Monate verteilt, für die "
                   f"sie gedacht waren ({T.eur0(cfg.bafoeg_monat)} pro Fördermonat). "
                   f"Ausgaben = {gezaehlt} (netto, Erstattungen gegengerechnet).")
        if mit_kindergeld:
            hinweis += f" Einnahmen inkl. {T.eur0(cfg.kindergeld_monat)} Kindergeld."
        if offen:
            hinweis += (f" {common.monat_name(v['monat_label'].iloc[-1])} ist noch nicht "
                        "vollständig — deshalb gestrichelt.")
        st.caption(hinweis)

    # ---- Unten: Kategorien des letzten vollständigen Monats + letzte Buchungen ----
    col_l, col_r = st.columns([1.2, 1])

    complete_labels = months[months["complete"]]["monat_label"].tolist()
    ref_month = complete_labels[-1] if complete_labels else latest

    with col_l, st.container(border=True):
        st.subheader(f"Konsum im {common.monat_name(ref_month)}")
        cat = A.konsum_by_cat_month(df)
        cat = cat[cat["monat_label"] == ref_month].sort_values("betrag")
        if cat.empty:
            st.caption("Keine Konsum-Ausgaben in diesem Monat.")
        else:
            fig = go.Figure(go.Bar(
                x=cat["betrag"], y=cat["kategorie"], orientation="h",
                marker_color=T.SERIES[0],
                text=[T.eur0(v) for v in cat["betrag"]],
                textposition="outside", cliponaxis=False,
                hovertemplate="%{y}: %{x:,.2f} €<extra></extra>"))
            fig.update_layout(height=max(300, 28 * len(cat) + 60),
                              xaxis_title="EUR", yaxis_title=None,
                              showlegend=False,
                              xaxis_range=[0, float(cat["betrag"].max()) * 1.18])
            st.plotly_chart(fig, width="stretch")

    with col_r, st.container(border=True):
        st.subheader("Letzte Buchungen")
        last = df.sort_values("buchung_date", ascending=False).head(12)
        show = last[["buchung", "empfaenger", "amount", "kategorie"]].copy()
        show.columns = ["Datum", "Empfänger", "Betrag", "Kategorie"]
        st.dataframe(
            show,
            column_config={
                "Betrag": st.column_config.NumberColumn(format="%.2f €"),
                "Empfänger": st.column_config.TextColumn(width="medium"),
            },
            hide_index=True, width="stretch", height=430)
