"""
Cyberpunk-Theme: Farb-Token, CSS, Plotly-Template, Format-Helfer.

Die 8 Serien-Farben sind gegen die dunkle Fläche #14111f validiert
(Lightness-Band, Chroma, CVD-Separation, Kontrast >= 3:1).
Neon-Glow ist reines UI-Chrome und wird nie als Datenfarbe verwendet.
"""
import streamlit as st
import plotly.graph_objects as go
import plotly.io as pio

# ---- Flächen & Text ----
BG_PAGE = "#0b0913"
BG_PANEL = "#14111f"
BG_RAISED = "#1b1729"
BORDER = "#2a2440"
GRID = "#221d33"
TEXT = "#ece9f7"
TEXT_2 = "#a49fc0"
TEXT_MUTED = "#6f6a8a"

# ---- Neon-Chrome (nur Deko/Text, keine Datenmarken) ----
NEON_CYAN = "#00e5ff"
NEON_MAGENTA = "#ff2e88"
NEON_VIOLET = "#b18cff"

# ---- Validierte Serien-Slots ----
SERIES = ["#00a2b8", "#f0327f", "#9d6bff", "#bd8300",
          "#26a35c", "#4d7cfe", "#e8623c", "#cf5fc0"]
C_INCOME = SERIES[0]    # cyan  = Einnahmen
C_EXPENSE = SERIES[1]   # magenta = Ausgaben
C_SALDO = SERIES[2]     # violett = Saldo / Linie
C_ACCENT = SERIES[3]    # amber = Markierung/Baseline
C_GOOD = "#26a35c"
C_BAD = "#f0327f"

FONT_BODY = "Inter, 'Segoe UI', sans-serif"
FONT_DISPLAY = "'Chakra Petch', 'Segoe UI', sans-serif"

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600;700&family=Inter:wght@400;500;600;700&display=swap');

html, body, [data-testid="stAppViewContainer"] * { font-family: Inter, 'Segoe UI', sans-serif; }

/* Material-Icons brauchen ihre eigene Font (globaler Override oben würde sie zu Text machen) */
[data-testid="stIconMaterial"], span[class*="material-symbols"] {
    font-family: 'Material Symbols Rounded' !important;
}

h1, h2, h3, [data-testid="stMetricLabel"] p {
    font-family: 'Chakra Petch', 'Segoe UI', sans-serif !important;
    letter-spacing: .02em;
}
h1 {
    color: #ece9f7;
    text-shadow: 0 0 18px rgba(0,229,255,.35), 0 0 42px rgba(240,50,127,.15);
}
h2, h3 { color: #d9d5ea; }

/* Metric-Kacheln */
[data-testid="stMetric"] {
    background: #14111f;
    border: 1px solid #2a2440;
    border-radius: 10px;
    padding: 14px 18px 12px 18px;
}
[data-testid="stMetricLabel"] p {
    color: #a49fc0 !important;
    text-transform: uppercase;
    font-size: .72rem !important;
    letter-spacing: .08em;
}
[data-testid="stMetricValue"] { font-weight: 600; }

/* Karten (bordered container) */
[data-testid="stVerticalBlockBorderWrapper"] > div {
    background: #14111f;
    border-radius: 12px;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background: #0e0b18;
    border-right: 1px solid #2a2440;
}
[data-testid="stSidebarNav"] a[aria-current="page"],
[data-testid="stSidebarNav"] a[aria-current="page"]:hover {
    background: rgba(0,229,255,.07);
    border-left: 3px solid #00e5ff;
    box-shadow: inset 0 0 18px rgba(0,229,255,.06);
}
[data-testid="stSidebarNav"] a[aria-current="page"] span { color: #00e5ff !important; }

/* Buttons */
button[kind="primary"] {
    box-shadow: 0 0 14px rgba(240,50,127,.35);
    border: 1px solid rgba(240,50,127,.6) !important;
}
button[kind="primary"]:hover { box-shadow: 0 0 22px rgba(240,50,127,.55); }

/* Eigene Bausteine */
.cp-eyebrow {
    font-family: 'Chakra Petch', sans-serif;
    font-size: .72rem;
    letter-spacing: .18em;
    text-transform: uppercase;
    color: #00e5ff;
    margin-bottom: 2px;
}
.cp-hero {
    background: linear-gradient(135deg, #16122a 0%, #14111f 55%, #1b1030 100%);
    border: 1px solid #2a2440;
    border-radius: 14px;
    padding: 22px 26px 20px 26px;
    margin-bottom: 8px;
    position: relative;
    overflow: hidden;
}
.cp-hero::after {
    content: "";
    position: absolute; inset: 0;
    background: radial-gradient(ellipse at top right, rgba(240,50,127,.12), transparent 55%),
                radial-gradient(ellipse at bottom left, rgba(0,229,255,.10), transparent 55%);
    pointer-events: none;
}
.cp-hero .big {
    font-size: 2.6rem;
    font-weight: 600;
    color: #ece9f7;
    line-height: 1.1;
}
.cp-hero .sub { color: #a49fc0; font-size: .95rem; margin-top: 6px; }

.cp-bar-wrap {
    background: #0b0913;
    border: 1px solid #2a2440;
    border-radius: 999px;
    height: 22px;
    overflow: hidden;
    margin: 10px 0 4px 0;
}
.cp-bar-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #00a2b8, #00e5ff);
    box-shadow: 0 0 16px rgba(0,229,255,.55);
    transition: width .6s ease;
}
.cp-bar-label {
    display: flex; justify-content: space-between;
    color: #a49fc0; font-size: .8rem;
}
.cp-pos { color: #2fc272; font-weight: 600; }
.cp-neg { color: #ff2e88; font-weight: 600; }

@media (prefers-reduced-motion: reduce) {
    .cp-bar-fill { transition: none; }
}
</style>
"""


def apply():
    """CSS injizieren und Plotly-Template registrieren. Einmal pro Seite aufrufen."""
    st.markdown(_CSS, unsafe_allow_html=True)
    _register_template()


def _register_template():
    if "cyberpunk" in pio.templates:
        pio.templates.default = "cyberpunk"
        return
    axis = dict(
        gridcolor=GRID, linecolor=BORDER, zerolinecolor=BORDER,
        tickfont=dict(color=TEXT_2), title_font=dict(color=TEXT_2),
        gridwidth=1, zerolinewidth=1,
    )
    pio.templates["cyberpunk"] = go.layout.Template(
        layout=dict(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(family=FONT_BODY, size=13, color=TEXT_2),
            title=dict(font=dict(family=FONT_DISPLAY, size=16, color=TEXT)),
            colorway=SERIES,
            separators=",.",
            xaxis=axis,
            yaxis=axis,
            legend=dict(orientation="h", yanchor="bottom", y=1.02,
                        bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_2)),
            hoverlabel=dict(bgcolor=BG_RAISED, bordercolor=BORDER,
                            font=dict(family=FONT_BODY, color=TEXT)),
            margin=dict(l=10, r=10, t=30, b=10),
        ),
        data=dict(
            bar=[go.Bar(marker=dict(line=dict(width=2, color=BG_PANEL)))],
        ),
    )
    pio.templates.default = "cyberpunk"


# ---------- Format-Helfer ----------

def eur(x: float, decimals: int = 2) -> str:
    """1234.5 -> '1.234,50 €' (deutsches Format)."""
    s = f"{x:,.{decimals}f}".replace(",", "@").replace(".", ",").replace("@", ".")
    return f"{s} €"


def eur0(x: float) -> str:
    return eur(x, 0)


def signed_eur(x: float, decimals: int = 0) -> str:
    return ("+" if x >= 0 else "−") + eur(abs(x), decimals)


def hero(eyebrow: str, big: str, sub: str = ""):
    st.markdown(
        f'<div class="cp-hero"><div class="cp-eyebrow">{eyebrow}</div>'
        f'<div class="big">{big}</div>'
        + (f'<div class="sub">{sub}</div>' if sub else "")
        + "</div>",
        unsafe_allow_html=True,
    )


def neon_bar(pct: float, left: str, right: str):
    """Signature-Element: Neon-Fortschrittsbalken (0..1)."""
    pct = max(0.0, min(1.0, pct)) * 100
    st.markdown(
        f'<div class="cp-bar-wrap"><div class="cp-bar-fill" style="width:{pct:.1f}%"></div></div>'
        f'<div class="cp-bar-label"><span>{left}</span><span>{right}</span></div>',
        unsafe_allow_html=True,
    )
