"""Monatsvergleich — ein Monat gegen den Durchschnitt aller anderen."""
import streamlit as st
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


def _buchungen_panel(df, kategorien: list[str], monat_label: str, titel: str):
    """Alle Buchungen hinter einem angeklickten Balken."""
    d = df[(df["monat_label"] == monat_label)
           & (df["kategorie"].isin(kategorien))].sort_values("buchung_date")
    with st.container(border=True):
        st.markdown(
            f'<div class="cp-eyebrow">Balken-Detail · {titel} · '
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
        st.caption(f"{len(d)} Buchungen · Summe {T.eur(d['amount'].sum())} · "
                   "Nochmal auf den Balken (oder ins Leere) klicken zum Schließen.")


def render():
    df = common.require_data()
    cfg = common.get_cfg()

    st.title("Monatsvergleich")

    months = A.month_status(df)
    labels = months["monat_label"].tolist()

    # ---- Filterzeile ----
    f1, f2 = st.columns([1, 1.4])
    with f1:
        target = st.selectbox(
            "Monat", options=list(reversed(labels)),
            format_func=common.monat_name)
    with f2:
        nur_studium = st.toggle(
            "Baseline nur Monate seit Studienstart", value=True,
            help="Aus: alle Monate im Datensatz zählen zur Baseline "
                 "(auch die vor dem Studium).")

    scope_start = cfg.studienstart.strftime("%Y-%m") if nur_studium else None
    comp = A.compare_month(df, target, scope_start=scope_start)
    if comp is None:
        # Zielmonat liegt vor dem Studienstart-Scope
        comp = A.compare_month(df, target, scope_start=None)
    if comp is None:
        st.info("Keine Daten für diesen Monat.")
        return

    if not comp.target_complete:
        st.warning(
            f"{common.monat_name(target)} ist noch nicht vollständig "
            f"(Datenstand {common.datenstand(df)}). Die Zahlen sind ein Zwischenstand — "
            "der Monat zählt selbst noch nicht zur Baseline anderer Vergleiche."
        )

    n_base = len(comp.baseline_months)
    delta_base = comp.target_konsum - comp.baseline_konsum
    pct_base = (delta_base / comp.baseline_konsum * 100) if comp.baseline_konsum else 0.0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"Konsum {common.monat_name(target)}", T.eur0(comp.target_konsum))
    c2.metric(f"Ø der {n_base} anderen Monate", T.eur0(comp.baseline_konsum),
              help="Nur vollständige Monate, der gewählte Monat zählt nie mit: "
                   + ", ".join(comp.baseline_months))
    c3.metric("Abweichung zur Baseline", T.signed_eur(delta_base),
              delta=f"{pct_base:+.0f} %", delta_color="inverse")
    if comp.vormonat is not None:
        dv = comp.target_konsum - comp.vormonat_konsum
        c4.metric(f"vs. {common.monat_name(comp.vormonat)}", T.signed_eur(dv),
                  delta=f"Vormonat: {T.eur0(comp.vormonat_konsum)}",
                  delta_color="off")

    # ---- Fairer Vergleich für angebrochene Monate: nur bis Monatstag X ----
    if not comp.target_complete and comp.baseline_months:
        tag = int(df.loc[df["monat_label"] == target, "buchung_date"].max().day)
        bis = A.konsum_bis_tag(df, tag)
        target_bis = float(bis.get(target, 0.0))
        base_bis = sum(float(bis.get(m, 0.0)) for m in comp.baseline_months) / len(comp.baseline_months)
        diff = target_bis - base_bis
        with st.container(border=True):
            st.markdown(f'<div class="cp-eyebrow">Fairer Vergleich · '
                        f'jeweils nur der 1.–{tag}. des Monats</div>',
                        unsafe_allow_html=True)
            f1, f2, f3 = st.columns(3)
            f1.metric(f"Konsum bis {tag}. {common.monat_name(target)}",
                      T.eur0(target_bis))
            f2.metric(f"Ø andere Monate bis zum {tag}.", T.eur0(base_bis),
                      help="Durchschnitt derselben Baseline-Monate, aber nur "
                           f"deren Buchungen vom 1. bis {tag}.")
            f3.metric("Differenz", T.signed_eur(diff),
                      delta=("mehr ausgegeben als sonst" if diff > 0
                             else "weniger ausgegeben als sonst"),
                      delta_color="inverse" if diff > 0 else "normal")

    st.write("")

    # ---- Kategorien: Monat vs Baseline ----
    with st.container(border=True):
        st.subheader("Kategorien im Vergleich")
        per = comp.per_cat.head(14).iloc[::-1]  # horizontal, größte oben
        fig = go.Figure()
        fig.add_bar(y=per["kategorie"], x=per["baseline"], orientation="h",
                    name=f"Ø andere Monate ({n_base})", marker_color=T.SERIES[0],
                    hovertemplate="%{y}<br>Baseline: %{x:,.2f} €<extra></extra>")
        fig.add_bar(y=per["kategorie"], x=per["target"], orientation="h",
                    name=common.monat_name(target), marker_color=T.SERIES[1],
                    hovertemplate="%{y}<br>" + common.monat_name(target)
                                  + ": %{x:,.2f} €<extra></extra>")
        fig.update_layout(barmode="group", height=max(340, 44 * len(per) + 80),
                          xaxis_title="EUR", yaxis_title=None,
                          bargap=0.25, bargroupgap=0.08)
        st.plotly_chart(fig, width="stretch")

        tab = comp.per_cat[["kategorie", "target", "baseline", "vormonat", "delta"]].copy()
        tab.columns = ["Kategorie", common.monat_name(target), "Ø andere",
                       "Vormonat", "Δ zur Baseline"]
        st.dataframe(
            tab,
            column_config={
                common.monat_name(target): st.column_config.NumberColumn(format="%.2f €"),
                "Ø andere": st.column_config.NumberColumn(format="%.2f €"),
                "Vormonat": st.column_config.NumberColumn(format="%.2f €"),
                "Δ zur Baseline": st.column_config.NumberColumn(format="%+.2f €"),
            },
            hide_index=True, width="stretch")

    # ---- Drill-Down: eine Kategorie über alle Monate ----
    with st.container(border=True):
        st.subheader("Eine Kategorie im Zeitverlauf")
        cats = comp.per_cat["kategorie"].tolist()
        sel = st.selectbox("Kategorie", cats)

        cm = A.konsum_by_cat_month(df)
        cm = cm[cm["kategorie"] == sel]
        base_labels = set(comp.baseline_months)
        hist = (months[["monat_label"]]
                .merge(cm[["monat_label", "betrag"]], on="monat_label", how="left")
                .fillna(0))
        if scope_start:
            hist = hist[hist["monat_label"] >= min([scope_start, target])]

        base_avg = (cm[cm["monat_label"].isin(base_labels)]["betrag"].sum()
                    / max(len(base_labels), 1))
        colors = [T.SERIES[1] if m == target else "#5a5670"
                  for m in hist["monat_label"]]
        fig = go.Figure()
        fig.add_bar(x=hist["monat_label"], y=hist["betrag"], marker_color=colors,
                    name=sel,
                    hovertemplate="%{x}<br>" + sel + ": %{y:,.2f} €<extra></extra>")
        fig.add_hline(y=base_avg, line_dash="dash", line_color=T.C_ACCENT,
                      annotation_text=f"Ø andere: {T.eur0(base_avg)}",
                      annotation_font_color=T.C_ACCENT)
        fig.update_layout(height=300, yaxis_title="EUR", showlegend=False)
        ev = st.plotly_chart(fig, width="stretch", key="drill_hist",
                             on_select="rerun", selection_mode="points")
        st.caption(f"{common.monat_name(target)} ist hervorgehoben, die Linie ist der "
                   f"Durchschnitt der Baseline-Monate. Balken anklicken zeigt die Buchungen.")
        pt = _selected_point(ev)
        if pt and pt.get("x"):
            _buchungen_panel(df, [sel], _monat_from_x(pt["x"]), sel)

    # ---- Alle Monate gestapelt nach Kategorie ----
    with st.container(border=True):
        st.subheader("Alle Monate nach Kategorie")
        cmap, top = common.cat_color_map(df)
        cat_all = A.konsum_by_cat_month(df)
        if scope_start:
            cat_all = cat_all[cat_all["monat_label"] >= min([scope_start, target])]
        folded = common.fold_categories(cat_all, top)

        fig = go.Figure()
        for kat in top + ["Andere"]:
            d = folded[folded["kategorie"] == kat]
            if d.empty:
                continue
            fig.add_bar(x=d["monat_label"], y=d["betrag"], name=kat,
                        marker_color=cmap[kat], customdata=[kat] * len(d),
                        hovertemplate="%{x}<br>" + kat + ": %{y:,.2f} €<extra></extra>")
        fig.update_layout(barmode="stack", height=380, yaxis_title="EUR")
        ev = st.plotly_chart(fig, width="stretch", key="drill_stack",
                             on_select="rerun", selection_mode="points")
        st.caption("Die 7 größten Konsum-Kategorien, der Rest ist „Andere“. "
                   "Farben bleiben über alle Filter stabil. "
                   "Segment anklicken zeigt die Buchungen dahinter.")
        pt = _selected_point(ev)
        if pt and pt.get("x"):
            cd = pt.get("customdata")
            kat = cd[0] if isinstance(cd, (list, tuple)) else cd
            if kat == "Andere":
                konsum_kats = df.loc[df["gruppe"].isin(A.KONSUM_GRUPPEN), "kategorie"].unique()
                kategorien = [k for k in konsum_kats if k not in top]
            else:
                kategorien = [kat] if kat else []
            if kategorien:
                _buchungen_panel(df, kategorien, _monat_from_x(pt["x"]), kat)
