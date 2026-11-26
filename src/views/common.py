"""Gemeinsame Daten-Zugriffe und Helfer für alle Views."""
import streamlit as st
import pandas as pd

import analysis as A
import theme as T

MONAT_NAMEN = {
    "01": "Januar", "02": "Februar", "03": "März", "04": "April",
    "05": "Mai", "06": "Juni", "07": "Juli", "08": "August",
    "09": "September", "10": "Oktober", "11": "November", "12": "Dezember",
}


@st.cache_data(ttl=5)
def get_df() -> pd.DataFrame:
    return A.load_df()


def get_cfg() -> A.Cfg:
    return A.load_cfg()


def refresh():
    get_df.clear()


def monat_name(label: str) -> str:
    """'2026-05' -> 'Mai 2026'"""
    y, m = label.split("-")
    return f"{MONAT_NAMEN[m]} {y}"


def require_data() -> pd.DataFrame:
    df = get_df()
    if df.empty:
        st.info("Noch keine Daten. Lade links in der Sidebar einen "
                "Sparkassen-Kontoauszug (PDF) hoch.")
        st.stop()
    return df


def cat_color_map(df: pd.DataFrame, top_n: int = 7) -> tuple[dict, list[str]]:
    """Stabile Kategorie→Farbe-Zuordnung für Stacks: Top-N Konsum-Kategorien
    (über den GESAMTEN Datensatz, damit Filter nicht umfärben) bekommen die
    validierten Serien-Slots in fester Reihenfolge, der Rest wird 'Andere'."""
    k = df[df["gruppe"].isin(A.KONSUM_GRUPPEN) & (df["amount"] < 0)]
    order = (-k.groupby("kategorie")["amount"].sum()).sort_values(ascending=False)
    top = list(order.index[:top_n])
    cmap = {cat: T.SERIES[i] for i, cat in enumerate(top)}
    cmap["Andere"] = "#5a5670"
    return cmap, top


def fold_categories(cat_month: pd.DataFrame, top: list[str]) -> pd.DataFrame:
    """Kategorien außerhalb der Top-N in 'Andere' zusammenfassen."""
    d = cat_month.copy()
    d["kategorie"] = d["kategorie"].where(d["kategorie"].isin(top), "Andere")
    return d.groupby(["monat_label", "kategorie"], as_index=False)["betrag"].sum()


def datenstand(df: pd.DataFrame) -> str:
    return df["buchung_date"].max().strftime("%d.%m.%Y")
