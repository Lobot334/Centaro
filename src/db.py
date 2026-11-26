"""
SQLite Datenbank für Transaktionen, Kategorien, Regeln.

Schema:
- transactions: alle Buchungen, dedupliziert über tx_id (Hash)
- rules:        Kategorisierungs-Regeln (manuell editierbar im UI)
- manual_overrides: Einzeltransaktionen, die per Hand umkategorisiert wurden
- settings:     Key-Value Konfig (Schwellwerte, etc.)
"""
import sqlite3
import re
from pathlib import Path
from contextlib import contextmanager

# Standard-Pfad zur Datenbank
DEFAULT_DB = Path(__file__).parent.parent / "data" / "finance.db"


DEFAULT_CATEGORIES = [
    # (name, gruppe, farbe)
    ("BAföG", "Einnahmen fix", "#26a35c"),
    ("Sonstige Einnahmen", "Einnahmen variabel", "#4d7cfe"),

    ("Miete", "Ausgaben fix", "#f0327f"),
    ("Sparplan ETF", "Sparen", "#00a2b8"),
    ("Abos", "Ausgaben fix", "#9d6bff"),
    ("Telefon/Internet", "Ausgaben fix", "#cf5fc0"),
    ("ÖPNV/Bahn Abo", "Ausgaben fix", "#4d7cfe"),

    ("Lebensmittel", "Ausgaben variabel", "#f0327f"),
    ("Bäcker/Café", "Ausgaben variabel", "#bd8300"),
    ("Restaurant/Auswärts", "Ausgaben variabel", "#cf5fc0"),
    ("Drogerie", "Ausgaben variabel", "#9d6bff"),
    ("Mobilität", "Ausgaben variabel", "#4d7cfe"),
    ("Tanken", "Ausgaben variabel", "#26a35c"),
    ("Kleidung", "Ausgaben variabel", "#00a2b8"),
    ("Freizeit/Sport", "Ausgaben variabel", "#26a35c"),
    ("Apotheke/Gesundheit", "Ausgaben variabel", "#00a2b8"),
    ("Shopping/Online", "Ausgaben variabel", "#bd8300"),
    ("Sonstiges", "Ausgaben variabel", "#8a8798"),

    ("Großausgabe (Einmalig)", "Einmalig", "#e8623c"),
    ("Eltern/Familie", "Einmalig", "#9d6bff"),

    ("BAföG-Rücklage", "Transfers", "#00a2b8"),
    ("Transfer eigenes Konto", "Transfers", "#6e6a85"),
    ("Bargeld", "Transfers", "#8a8798"),
]


# Generic starter rules only. Personal rules (own name, family, local shops) are created
# by the user in the UI and live in the database, never in the code.
# (rule_name, category, recipient_pattern, purpose_pattern, amount_min, amount_max, priority)
DEFAULT_RULES = [
    # Only bookings with a BAföG file number (511-...). Card payments to the same
    # cashier's office ("8881...x... DATE ..., ... UHR") are not BAföG.
    ("BAföG", "BAföG", r"LANDESOBERKASSE\s+BADEN", r"511-", None, None, 950),
    ("Bundesagentur für Arbeit", "Sonstige Einnahmen", r"BUNDESAGENTUR", "", 0.01, None, 935),

    ("PayPal Rest", "Sonstiges", r"PAYPAL", "", None, None, 100),

    ("O2 Telefonica", "Telefon/Internet", r"TELEFONICA", "", None, None, 880),

    ("DB Abo", "ÖPNV/Bahn Abo", r"DB\s+VERTRIEB|DB\s+FERNVERKEHR", r"Abo", None, None, 870),
    ("Deutsche Bahn", "Mobilität", r"DB\s+VERTRIEB|DB\s+FERNVERKEHR|LE\s+CROBAG|HAFERKATER", "", None, None, 200),
    ("PitStop Werkstatt", "Mobilität", r"PITSTOP", "", None, None, 200),

    ("DAV Alpenverein", "Abos", r"DAV\s+SEKTION", "", None, None, 850),
    ("Semesterbeitrag", "Abos", r"HOCHSCHULE|UNIVERSIT", "", None, None, 840),

    ("Aktiv Markt", "Lebensmittel", r"AKTIV\s+MARKT", "", None, None, 800),
    ("LIDL", "Lebensmittel", r"LIDL", "", None, None, 800),
    ("PENNY", "Lebensmittel", r"PENNY", "", None, None, 800),
    ("REWE", "Lebensmittel", r"REWE", "", None, None, 800),
    ("ALDI", "Lebensmittel", r"ALDI", "", None, None, 800),
    ("EDEKA", "Lebensmittel", r"EDEKA|NEUKAUF", "", None, None, 800),
    ("ALNATURA", "Lebensmittel", r"ALNATURA", "", None, None, 800),
    ("SPAR", "Lebensmittel", r"SPAR\s+DANKT", "", None, None, 800),

    ("BackWerk", "Bäcker/Café", r"BACKWERK", "", None, None, 750),
    ("Starbucks", "Bäcker/Café", r"STARBUCKS", "", None, None, 750),

    ("LOsteria", "Restaurant/Auswärts", r"LOSTERIA|GASTHAUS|RESTAURANT", "", None, None, 700),
    ("Fast Food", "Restaurant/Auswärts", r"MCDONALD|BURGER\s+KING", "", None, None, 700),

    ("DM/Rossmann", "Drogerie", r"DM\s+DROGERIE|ROSSMANN|TEDI", "", None, None, 650),
    ("Tanken", "Tanken", r"AVIA|SHELL|ARAL|OMV|ESSO|TANKSTELLE", "", None, None, 600),
    ("Apotheke", "Apotheke/Gesundheit", r"APOTHEKE", "", None, None, 550),
    ("Kleidung", "Kleidung", r"C\.A\s+STORE|C&A|NEW\s+YORKER|DEICHMANN|KIK", "", None, None, 500),

    ("Bargeldabhebung", "Bargeld", r"GA\s+NR\d+|BARGELDAUSZAHLUNG", "", None, None, 400),
    ("Bargeldeinzahlung", "Bargeld", r"BARGELDEINZAHLUNG", "", None, None, 400),

    # Account fee: stated in the purpose, recipient is empty
    ("Kontoführung", "Abos", "", r"ENTGELTABSCHLUSS|KONTOFÜHRUNG", None, None, 300),
    ("Amazon", "Shopping/Online", r"AMAZON", "", None, None, 640),
    ("Bundeskasse", "Sonstiges", r"BUNDESKASSE", "", None, None, 250),

    # Catch-all for large one-off expenses (low priority)
    ("Großausgabe Auffang", "Großausgabe (Einmalig)", "", "", None, -200.0, 50),
]


@contextmanager
def get_conn(db_path: Path | str = DEFAULT_DB):
    """Context manager für DB Connection mit aktivierten Foreign Keys."""
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | str = DEFAULT_DB):
    """Erstelle Schema und seede Defaults wenn DB neu ist."""
    with get_conn(db_path) as conn:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                tx_id TEXT PRIMARY KEY,
                buchung TEXT NOT NULL,
                wertstellung TEXT NOT NULL,
                amount REAL NOT NULL,
                empfaenger TEXT NOT NULL,
                verwendungszweck TEXT NOT NULL,
                booking_type TEXT,
                imported_at TEXT DEFAULT (datetime('now')),
                source_pdf TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS categories (
                name TEXT PRIMARY KEY,
                gruppe TEXT NOT NULL,
                farbe TEXT NOT NULL,
                sort_order INTEGER DEFAULT 0
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS rules (
                rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                rule_name TEXT NOT NULL,
                kategorie TEXT NOT NULL,
                empf_pattern TEXT DEFAULT '',
                verw_pattern TEXT DEFAULT '',
                amount_min REAL,
                amount_max REAL,
                prioritaet INTEGER DEFAULT 100,
                aktiv INTEGER DEFAULT 1,
                FOREIGN KEY (kategorie) REFERENCES categories(name)
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS manual_overrides (
                tx_id TEXT PRIMARY KEY,
                kategorie TEXT NOT NULL,
                note TEXT,
                set_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (tx_id) REFERENCES transactions(tx_id),
                FOREIGN KEY (kategorie) REFERENCES categories(name)
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        # Seede Kategorien: fehlende ergänzen (idempotent, auch für bestehende DBs)
        for i, (name, gruppe, farbe) in enumerate(DEFAULT_CATEGORIES):
            c.execute(
                "INSERT OR IGNORE INTO categories (name, gruppe, farbe, sort_order) VALUES (?, ?, ?, ?)",
                (name, gruppe, farbe, i),
            )

        # Migration: Sparplan ETF ist Sparen, keine Konsum-Ausgabe
        c.execute("UPDATE categories SET gruppe = 'Sparen' WHERE name = 'Sparplan ETF'")

        # Migration: kaputtes Lookahead ohne Anker matchte immer -> Sparraten
        # rutschten in "Transfer eigenes Konto"
        c.execute("""
            UPDATE rules SET verw_pattern = '^(?!.*Sparplanname)'
            WHERE rule_name = 'Eigenes Konto (Großtransfer)'
              AND verw_pattern = '(?!Sparplanname)'
        """)

        # Migration: Kategorie-Farben einmalig auf die Neon-Palette heben
        if c.execute("SELECT value FROM settings WHERE key = 'farben_v2'").fetchone() is None:
            for name, _gruppe, farbe in DEFAULT_CATEGORIES:
                c.execute("UPDATE categories SET farbe = ? WHERE name = ?", (farbe, name))
            c.execute("INSERT INTO settings (key, value) VALUES ('farben_v2', '1')")

        # Seede Regeln wenn leer
        if c.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 0:
            for (name, kat, ep, vp, amin, amax, prio) in DEFAULT_RULES:
                c.execute("""
                    INSERT INTO rules (rule_name, kategorie, empf_pattern, verw_pattern,
                                       amount_min, amount_max, prioritaet)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (name, kat, ep, vp, amin, amax, prio))
        else:
            # Migration bestehender DBs: neue Regeln nachziehen, kaputte fixen
            c.execute("""
                UPDATE rules SET empf_pattern = '', verw_pattern = 'ENTGELTABSCHLUSS|KONTOFÜHRUNG'
                WHERE rule_name = 'Kontoführung' AND verw_pattern = ''
            """)
            # Migration: BAföG nur noch mit Aktenzeichen, sonst fielen Kartenzahlungen
            # an die Landesoberkasse als negative BAföG-Zahlungen in die Statistik
            c.execute("""
                UPDATE rules SET verw_pattern = '511-'
                WHERE rule_name = 'BAföG' AND verw_pattern = ''
            """)
            existing_names = {r[0] for r in c.execute("SELECT rule_name FROM rules").fetchall()}
            for (name, kat, ep, vp, amin, amax, prio) in DEFAULT_RULES:
                if name not in existing_names:
                    c.execute("""
                        INSERT INTO rules (rule_name, kategorie, empf_pattern, verw_pattern,
                                           amount_min, amount_max, prioritaet)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (name, kat, ep, vp, amin, amax, prio))

        # Seede Settings
        defaults = [
            ("grossausgabe_schwelle", "200"),
            ("waehrung", "EUR"),
            # BAföG / Studium
            ("studienstart", "01.10.2025"),
            ("semester_anzahl", "9"),
            ("bafoeg_monat", "855"),
            ("bafoeg_rate", "427.50"),
            ("kindergeld_monat", "259"),
            ("eigenkonto_pattern", ""),
        ]
        for k, v in defaults:
            c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))


def upsert_transactions(txs: list[dict], source_pdf: str = "",
                        db_path: Path | str = DEFAULT_DB) -> tuple[int, int]:
    """Importiere Transaktionen idempotent. Returns (neu, schon_vorhanden)."""
    neu = 0
    skip = 0
    with get_conn(db_path) as conn:
        for t in txs:
            existing = conn.execute(
                "SELECT 1 FROM transactions WHERE tx_id = ?", (t["tx_id"],)
            ).fetchone()
            if existing:
                skip += 1
                continue
            conn.execute("""
                INSERT INTO transactions
                (tx_id, buchung, wertstellung, amount, empfaenger,
                 verwendungszweck, booking_type, source_pdf)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                t["tx_id"], t["buchung"], t["wertstellung"], t["amount"],
                t["empfaenger"], t["verwendungszweck"], t.get("booking_type"),
                source_pdf,
            ))
            neu += 1
    return neu, skip


def get_rules(db_path: Path | str = DEFAULT_DB) -> list[dict]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM rules WHERE aktiv = 1 ORDER BY prioritaet DESC, rule_id ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_ruecklage_cfg(db_path: Path | str = DEFAULT_DB) -> dict:
    """Konfiguration für die Erkennung von BAföG-Rücklage-Transfers."""
    return {
        "pattern": get_setting("eigenkonto_pattern", "", db_path),
        "rate": float(get_setting("bafoeg_rate", "427.50", db_path)),
    }


def is_ruecklage_transfer(tx: dict, cfg: dict) -> bool:
    """Überweisung ans eigene Konto über ein Vielfaches der BAföG-Rate?

    Das ist Geld, das für die Darlehens-Rückzahlung beiseite gelegt wird.
    Positive Beträge (Rückholung) zählen ebenfalls, damit die Netto-Rücklage stimmt.
    """
    empf = (tx.get("empfaenger") or "").upper()
    verw = (tx.get("verwendungszweck") or "").upper()
    amount = abs(float(tx.get("amount") or 0))
    rate = cfg["rate"]
    if not cfg["pattern"] or amount < rate - 0.01 or "SPARPLANNAME" in verw:
        return False
    try:
        if not re.search(cfg["pattern"], empf, re.IGNORECASE):
            return False
    except re.error:
        return False
    n = round(amount / rate)
    return n >= 1 and abs(amount - n * rate) < 0.02


def categorize(tx: dict, rules: list[dict], ruecklage_cfg: dict | None = None) -> str:
    """Wende Regeln in Prioritätsreihenfolge an. Systemregel BAföG-Rücklage zuerst."""
    empf = (tx.get("empfaenger") or "").upper()
    verw = (tx.get("verwendungszweck") or "").upper()
    amount = float(tx.get("amount") or 0)

    if ruecklage_cfg and is_ruecklage_transfer(tx, ruecklage_cfg):
        return "BAföG-Rücklage"

    for r in rules:
        ep = r.get("empf_pattern") or ""
        vp = r.get("verw_pattern") or ""
        amin = r.get("amount_min")
        amax = r.get("amount_max")

        if ep:
            try:
                if not re.search(ep, empf, re.IGNORECASE):
                    continue
            except re.error:
                continue
        if vp:
            try:
                if not re.search(vp, verw, re.IGNORECASE):
                    continue
            except re.error:
                continue
        if amin is not None and amount < amin:
            continue
        if amax is not None and amount > amax:
            continue
        return r["kategorie"]
    return "Sonstiges"


def get_categorized_transactions(db_path: Path | str = DEFAULT_DB) -> list[dict]:
    """Hole alle Transaktionen mit aktueller Kategorisierung (Override > Systemregel > Regel)."""
    rules = get_rules(db_path)
    ruecklage_cfg = get_ruecklage_cfg(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute("""
            SELECT t.*, mo.kategorie AS override_kategorie, mo.note AS override_note
            FROM transactions t
            LEFT JOIN manual_overrides mo ON t.tx_id = mo.tx_id
            ORDER BY t.buchung DESC
        """).fetchall()

    result = []
    for r in rows:
        d = dict(r)
        if d.get("override_kategorie"):
            d["kategorie"] = d["override_kategorie"]
            d["kategorie_source"] = "manual"
        else:
            d["kategorie"] = categorize(d, rules, ruecklage_cfg)
            d["kategorie_source"] = "rule"
        result.append(d)
    return result


def set_manual_category(tx_id: str, kategorie: str, note: str = "",
                        db_path: Path | str = DEFAULT_DB):
    with get_conn(db_path) as conn:
        conn.execute("""
            INSERT INTO manual_overrides (tx_id, kategorie, note)
            VALUES (?, ?, ?)
            ON CONFLICT(tx_id) DO UPDATE SET
                kategorie = excluded.kategorie,
                note = excluded.note,
                set_at = datetime('now')
        """, (tx_id, kategorie, note))


def clear_manual_category(tx_id: str, db_path: Path | str = DEFAULT_DB):
    with get_conn(db_path) as conn:
        conn.execute("DELETE FROM manual_overrides WHERE tx_id = ?", (tx_id,))


def get_categories(db_path: Path | str = DEFAULT_DB) -> list[dict]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM categories ORDER BY sort_order, name"
        ).fetchall()
        return [dict(r) for r in rows]


def get_setting(key: str, default: str = "", db_path: Path | str = DEFAULT_DB) -> str:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str, db_path: Path | str = DEFAULT_DB):
    with get_conn(db_path) as conn:
        conn.execute("""
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, value))


def update_rule(rule_id: int, **fields):
    """Update eine Regel. Erlaubte Felder: rule_name, kategorie, empf_pattern,
    verw_pattern, amount_min, amount_max, prioritaet, aktiv."""
    allowed = {"rule_name", "kategorie", "empf_pattern", "verw_pattern",
               "amount_min", "amount_max", "prioritaet", "aktiv"}
    sets = [f"{k} = ?" for k in fields if k in allowed]
    vals = [fields[k] for k in fields if k in allowed]
    if not sets:
        return
    vals.append(rule_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE rules SET {', '.join(sets)} WHERE rule_id = ?", vals)


def add_rule(rule_name: str, kategorie: str, empf_pattern: str = "",
             verw_pattern: str = "", amount_min: float | None = None,
             amount_max: float | None = None, prioritaet: int = 100):
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO rules (rule_name, kategorie, empf_pattern, verw_pattern,
                               amount_min, amount_max, prioritaet)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (rule_name, kategorie, empf_pattern, verw_pattern,
              amount_min, amount_max, prioritaet))


def delete_rule(rule_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM rules WHERE rule_id = ?", (rule_id,))


def add_category(name: str, gruppe: str, farbe: str = "#8a8798",
                 db_path: Path | str = DEFAULT_DB):
    with get_conn(db_path) as conn:
        max_sort = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM categories").fetchone()[0]
        conn.execute(
            "INSERT OR IGNORE INTO categories (name, gruppe, farbe, sort_order) VALUES (?, ?, ?, ?)",
            (name, gruppe, farbe, max_sort + 1),
        )


def update_category(name: str, gruppe: str, farbe: str, db_path: Path | str = DEFAULT_DB):
    with get_conn(db_path) as conn:
        conn.execute("UPDATE categories SET gruppe = ?, farbe = ? WHERE name = ?",
                     (gruppe, farbe, name))


def get_import_history(db_path: Path | str = DEFAULT_DB) -> list[dict]:
    """Welche PDFs wurden wann importiert, wie viele Buchungen je Quelle."""
    with get_conn(db_path) as conn:
        rows = conn.execute("""
            SELECT COALESCE(NULLIF(source_pdf, ''), '(unbekannt)') AS quelle,
                   COUNT(*) AS buchungen,
                   MIN(imported_at) AS importiert_am
            FROM transactions
            GROUP BY source_pdf
            ORDER BY importiert_am DESC
        """).fetchall()
        return [dict(r) for r in rows]
