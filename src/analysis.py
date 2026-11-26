"""
Alle Berechnungen auf den kategorisierten Transaktionen.

Reine Funktionen auf DataFrames — kein Streamlit, kein SQL. Die Views rufen
hier rein und rendern nur noch.

Begriffe:
- Konsum:   Ausgaben in den Gruppen "Ausgaben fix" + "Ausgaben variabel"
            (netto, d.h. Erstattungen in denselben Kategorien gegengerechnet).
- Einmalig: Großausgaben / Eltern-Verrechnungen — zählen NICHT zum normalen Monat.
- Sparen:   ETF-Sparplan — verlässt das Konto, ist aber kein Konsum.
- Transfers: Umbuchungen (eigenes Konto, Onkel, Bargeld, BAföG-Rücklage) —
            kein Einkommen, keine Ausgabe.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

import db as DB

EINNAHME_GRUPPEN = {"Einnahmen fix", "Einnahmen variabel"}
KONSUM_GRUPPEN = {"Ausgaben fix", "Ausgaben variabel"}

# Gesetzlicher Deckel für die BAföG-Darlehensrückzahlung (§ 18 BAföG)
BAFOEG_DECKEL = 10_010.0


def load_df() -> pd.DataFrame:
    """Kategorisierte Transaktionen als DataFrame mit Zeit- und Gruppen-Spalten."""
    txs = DB.get_categorized_transactions()
    if not txs:
        return pd.DataFrame()
    df = pd.DataFrame(txs)
    df["buchung_date"] = pd.to_datetime(df["buchung"], format="%d.%m.%Y")
    df["monat"] = df["buchung_date"].dt.to_period("M").dt.to_timestamp()
    df["monat_label"] = df["buchung_date"].dt.strftime("%Y-%m")
    cats = pd.DataFrame(DB.get_categories())
    df = df.merge(cats[["name", "gruppe", "farbe"]],
                  left_on="kategorie", right_on="name", how="left")
    df = df.drop(columns=["name"])
    df["gruppe"] = df["gruppe"].fillna("Ausgaben variabel")
    df["farbe"] = df["farbe"].fillna("#8a8798")
    return df.sort_values("buchung_date").reset_index(drop=True)


@dataclass
class Cfg:
    studienstart: date
    semester_anzahl: int
    bafoeg_monat: float
    bafoeg_rate: float
    kindergeld_monat: float

    @property
    def frei_pro_monat(self) -> float:
        """Frei verfügbares Grund-Budget: geschenkte BAföG-Hälfte + Kindergeld."""
        return self.bafoeg_monat - self.bafoeg_rate + self.kindergeld_monat

    @property
    def foerder_monate(self) -> int:
        return self.semester_anzahl * 6

    @property
    def foerder_ende(self) -> date:
        """Letzter Fördermonat (Monatsanfang)."""
        m = self.studienstart.month - 1 + self.foerder_monate - 1
        return date(self.studienstart.year + m // 12, m % 12 + 1, 1)


def load_cfg() -> Cfg:
    def _f(key: str, default: str) -> float:
        return float(DB.get_setting(key, default).replace(",", "."))
    start_raw = DB.get_setting("studienstart", "01.10.2025")
    d, m, y = (int(x) for x in start_raw.split("."))
    return Cfg(
        studienstart=date(y, m, 1),
        semester_anzahl=int(float(DB.get_setting("semester_anzahl", "9"))),
        bafoeg_monat=_f("bafoeg_monat", "855"),
        bafoeg_rate=_f("bafoeg_rate", "427.50"),
        kindergeld_monat=_f("kindergeld_monat", "259"),
    )


# ---------- Monats-Gerüst ----------

def month_status(df: pd.DataFrame) -> pd.DataFrame:
    """Pro Monat: complete-Flag. Ein Monat ist vollständig, wenn die Daten
    über sein Monatsende hinausreichen."""
    max_date = df["buchung_date"].max()
    months = df[["monat", "monat_label"]].drop_duplicates().sort_values("monat")
    month_end = months["monat"] + pd.offsets.MonthEnd(0)
    months["complete"] = month_end <= max_date
    return months.reset_index(drop=True)


def monthly_by_gruppe(df: pd.DataFrame) -> pd.DataFrame:
    """Pro Monat: Einnahmen (Giro), Konsum, Sparen, Einmalig (netto, Vorzeichen)."""
    def _sum(g: pd.DataFrame, gruppen: set[str]) -> float:
        return g.loc[g["gruppe"].isin(gruppen), "amount"].sum()

    rows = []
    for (label, monat), g in df.groupby(["monat_label", "monat"]):
        rows.append({
            "monat_label": label,
            "monat": monat,
            "einnahmen": _sum(g, EINNAHME_GRUPPEN),
            "konsum": _sum(g, KONSUM_GRUPPEN),
            "sparen": _sum(g, {"Sparen"}),
            "einmalig": _sum(g, {"Einmalig"}),
        })
    out = pd.DataFrame(rows).sort_values("monat").reset_index(drop=True)
    status = month_status(df)
    return out.merge(status[["monat_label", "complete"]], on="monat_label")


def konsum_by_cat_month(df: pd.DataFrame) -> pd.DataFrame:
    """Konsum-Ausgaben je Kategorie und Monat (positive Werte)."""
    k = df[df["gruppe"].isin(KONSUM_GRUPPEN)].copy()
    out = k.groupby(["monat_label", "kategorie", "farbe"], as_index=False)["amount"].sum()
    out["betrag"] = -out["amount"]
    return out[out["betrag"] > 0]


# ---------- BAföG ----------

@dataclass
class BafoegStats:
    erhalten: float            # netto erhaltene BAföG-Zahlungen
    raten_erhalten: int        # entspricht n Monatsraten
    darlehen_bisher: float     # zurückzuzahlende Hälfte des Erhaltenen
    ruecklage_ist: float       # netto beiseite gelegt (Tagesgeld)
    ruecklage_raten: int
    luecke: float              # darlehen_bisher - ruecklage_ist (liegt noch auf Giro)
    monate_verbleibend: int    # Fördermonate nach dem letzten Datenmonat
    erwartet_zukunft: float    # noch zu erwartende Zahlungen
    gesamt_projektion: float   # erhalten + zukünftig
    darlehen_projektion: float # Hälfte davon
    darlehen_gedeckelt: float  # min(darlehen_projektion, gesetzl. Deckel)
    foerder_ende: date = field(default=None)
    transfers: pd.DataFrame = field(default=None)


def bafoeg_stats(df: pd.DataFrame, cfg: Cfg) -> BafoegStats:
    bafoeg = df[df["kategorie"] == "BAföG"]
    erhalten = float(bafoeg["amount"].sum())

    rk = df[df["kategorie"] == "BAföG-Rücklage"]
    ruecklage_ist = float(-rk["amount"].sum())

    darlehen_bisher = erhalten / 2

    # Verbleibende Fördermonate: nach dem letzten Datenmonat bis Förderende
    last_month = df["monat"].max().date() if not df.empty else cfg.studienstart
    ende = cfg.foerder_ende
    verbleibend = (ende.year - last_month.year) * 12 + (ende.month - last_month.month)
    verbleibend = max(verbleibend, 0)

    erwartet = verbleibend * cfg.bafoeg_monat
    gesamt = erhalten + erwartet
    darlehen_proj = gesamt / 2

    return BafoegStats(
        erhalten=erhalten,
        raten_erhalten=round(erhalten / cfg.bafoeg_monat),
        darlehen_bisher=darlehen_bisher,
        ruecklage_ist=ruecklage_ist,
        ruecklage_raten=round(ruecklage_ist / cfg.bafoeg_rate),
        luecke=darlehen_bisher - ruecklage_ist,
        monate_verbleibend=verbleibend,
        erwartet_zukunft=erwartet,
        gesamt_projektion=gesamt,
        darlehen_projektion=darlehen_proj,
        darlehen_gedeckelt=min(darlehen_proj, BAFOEG_DECKEL),
        foerder_ende=ende,
        transfers=rk.sort_values("buchung_date", ascending=False),
    )


def bafoeg_timeline(df: pd.DataFrame) -> pd.DataFrame:
    """Kumulierte Kurven: Darlehens-Soll (Hälfte des Erhaltenen) vs. Rücklage-Ist."""
    months = month_status(df)[["monat", "monat_label"]]
    b = (df[df["kategorie"] == "BAföG"].groupby("monat_label")["amount"].sum() / 2)
    r = -df[df["kategorie"] == "BAföG-Rücklage"].groupby("monat_label")["amount"].sum()
    out = months.copy()
    out["soll"] = out["monat_label"].map(b).fillna(0).cumsum()
    out["ist"] = out["monat_label"].map(r).fillna(0).cumsum()
    return out


# ---------- BAföG geglättet ----------

# Im Verwendungszweck der Landesoberkasse steht der Zielmonat der Zahlung:
# "511-000000227003-2026/02/4100057684/..." -> Februar 2026 ist der LETZTE
# abgedeckte Monat. Nachzahlungen decken n = Betrag / Monatsrate Monate rückwärts ab.
_ZIELMONAT_RE = re.compile(r"/(20\d{2})/(0[1-9]|1[0-2])/")


def _zielmonat(verwendungszweck: str, buchung: pd.Timestamp) -> pd.Period:
    """Letzter von einer Zahlung abgedeckter Monat."""
    m = _ZIELMONAT_RE.search(verwendungszweck or "")
    if m:
        return pd.Period(f"{m.group(1)}-{m.group(2)}", freq="M")
    # Ohne Marker: Ende des Monats gezahlt = Geld für den Folgemonat
    return buchung.to_period("M") + 1


def bafoeg_verteilt(df: pd.DataFrame, cfg: Cfg) -> pd.Series:
    """BAföG auf die Monate verteilt, für die es gedacht war (Index: 'YYYY-MM').

    Eine Zahlung über n Monatsraten wird gleichmäßig auf die n Monate bis
    einschließlich des Zielmonats gelegt. Rückforderungen (negative Beträge)
    bleiben im Buchungsmonat.
    """
    b = df[df["kategorie"] == "BAföG"]
    if b.empty:
        return pd.Series(dtype=float)

    verteilt: dict[str, float] = {}
    for _, row in b.iterrows():
        betrag = float(row["amount"])
        if betrag <= 0:
            monate = [row["monat_label"]]
        else:
            n = max(1, round(betrag / cfg.bafoeg_monat))
            ende = _zielmonat(row.get("verwendungszweck", ""), row["buchung_date"])
            monate = [str(ende - i) for i in range(n - 1, -1, -1)]
        anteil = betrag / len(monate)
        for label in monate:
            verteilt[label] = verteilt.get(label, 0.0) + anteil

    return pd.Series(verteilt).sort_index()


VERLAUF_EXTRAS = {
    "ETF-Sparplan": "Sparen",
    "Einmaliges": "Einmalig",
    "Transfers": "Transfers",
}


def einnahmen_ausgaben_verlauf(df: pd.DataFrame, cfg: Cfg,
                               mit_kindergeld: bool = True,
                               extra_gruppen: set[str] | None = None) -> pd.DataFrame:
    """Monatsverlauf für den Linien-Chart. Vorzeichen: Einnahmen +, Ausgaben −.

    einnahmen = verteiltes BAföG + übrige Einnahmen
                + optional Kindergeld
    ausgaben  = Konsum (Ausgaben fix + variabel) plus optional weitere Gruppen
                aus `extra_gruppen` (siehe VERLAUF_EXTRAS), jeweils netto
    saldo     = einnahmen + ausgaben, also was im Monat überwiegt
    """
    monate = month_status(df)[["monat", "monat_label", "complete"]].copy()
    gruppen = KONSUM_GRUPPEN | set(extra_gruppen or ())

    bafoeg = bafoeg_verteilt(df, cfg)
    uebrig = (df[df["gruppe"].isin(EINNAHME_GRUPPEN) & (df["kategorie"] != "BAföG")]
              .groupby("monat_label")["amount"].sum())
    raus = df[df["gruppe"].isin(gruppen)].groupby("monat_label")["amount"].sum()

    monate["bafoeg"] = monate["monat_label"].map(bafoeg).fillna(0.0)
    monate["sonstige_einnahmen"] = monate["monat_label"].map(uebrig).fillna(0.0)
    monate["kindergeld"] = cfg.kindergeld_monat if mit_kindergeld else 0.0
    monate["einnahmen"] = (monate["bafoeg"] + monate["sonstige_einnahmen"]
                           + monate["kindergeld"])
    monate["ausgaben"] = monate["monat_label"].map(raus).fillna(0.0)
    monate["saldo"] = monate["einnahmen"] + monate["ausgaben"]
    return monate.reset_index(drop=True)


# ---------- Budget-Check ----------

def budget_check(df: pd.DataFrame, cfg: Cfg) -> pd.DataFrame:
    """Pro vollständigem Monat seit Studienstart: Konsum + Sparen vs. freiem Budget.

    frei = geschenkte BAföG-Hälfte + Kindergeld + variable Einnahmen des Monats.
    saldo > 0: unter Budget (Puffer). saldo < 0: die Rücklage wird angeknabbert.
    """
    m = monthly_by_gruppe(df)
    start_label = cfg.studienstart.strftime("%Y-%m")
    m = m[m["monat_label"] >= start_label].copy()

    var = (df[df["gruppe"] == "Einnahmen variabel"]
           .groupby("monat_label")["amount"].sum())
    m["var_einnahmen"] = m["monat_label"].map(var).fillna(0)
    m["frei"] = cfg.frei_pro_monat + m["var_einnahmen"]
    m["verbraucht"] = -(m["konsum"] + m["sparen"])
    m["saldo"] = m["frei"] - m["verbraucht"]
    m["saldo_kum"] = m["saldo"].where(m["complete"]).fillna(0).cumsum()
    return m


def konsum_bis_tag(df: pd.DataFrame, tag: int) -> pd.Series:
    """Konsum je Monat, aber nur Buchungen bis einschließlich Monatstag `tag`.
    Positive Werte = Ausgaben. Fairer Vergleich für angebrochene Monate."""
    k = df[df["gruppe"].isin(KONSUM_GRUPPEN) & (df["buchung_date"].dt.day <= tag)]
    return -k.groupby("monat_label")["amount"].sum()


# ---------- Monatsvergleich ----------

@dataclass
class MonthComparison:
    target: str
    target_complete: bool
    baseline_months: list[str]
    target_konsum: float
    baseline_konsum: float          # Ø pro Baseline-Monat
    vormonat: str | None
    vormonat_konsum: float | None
    per_cat: pd.DataFrame           # kategorie, farbe, target, baseline, vormonat, delta


def compare_month(df: pd.DataFrame, target: str,
                  scope_start: str | None = None) -> MonthComparison | None:
    """Vergleiche einen Monat gegen den Durchschnitt aller anderen VOLLSTÄNDIGEN
    Monate (der Zielmonat selbst zählt nie zur Baseline) und gegen den Vormonat."""
    status = month_status(df)
    if scope_start:
        status = status[status["monat_label"] >= scope_start]
    labels = status["monat_label"].tolist()
    if target not in labels:
        return None

    baseline = [m for m in labels
                if m != target and bool(status.set_index("monat_label")["complete"].get(m))]
    idx = labels.index(target)
    vormonat = labels[idx - 1] if idx > 0 else None

    cat = konsum_by_cat_month(df)
    cat = cat[cat["monat_label"].isin(set(labels))]

    def _total(label: str) -> float:
        return float(cat.loc[cat["monat_label"] == label, "betrag"].sum())

    target_total = _total(target)
    baseline_total = (sum(_total(m) for m in baseline) / len(baseline)) if baseline else 0.0

    # Pro Kategorie
    pivot = cat.pivot_table(index=["kategorie", "farbe"], columns="monat_label",
                            values="betrag", aggfunc="sum").fillna(0)
    per = pd.DataFrame(index=pivot.index)
    per["target"] = pivot[target] if target in pivot else 0.0
    per["baseline"] = pivot[[m for m in baseline if m in pivot]].mean(axis=1) if baseline else 0.0
    per["vormonat"] = pivot[vormonat] if (vormonat and vormonat in pivot) else 0.0
    per["delta"] = per["target"] - per["baseline"]
    per = per.reset_index().sort_values("target", ascending=False)
    per = per[(per["target"] > 0) | (per["baseline"] > 0.5)]

    target_complete = bool(status.set_index("monat_label")["complete"].get(target))
    return MonthComparison(
        target=target,
        target_complete=target_complete,
        baseline_months=baseline,
        target_konsum=target_total,
        baseline_konsum=baseline_total,
        vormonat=vormonat,
        vormonat_konsum=_total(vormonat) if vormonat else None,
        per_cat=per,
    )
