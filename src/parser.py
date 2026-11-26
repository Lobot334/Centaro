"""
Parser for Sparkasse 'Druckansicht' PDF account statements.

Cross-Platform: Nutzt pypdfium2 (gebundeltes PDFium von Google). Kein
poppler-utils, kein pdftotext-Binary nötig. Läuft direkt auf Windows,
Mac und Linux nach `pip install pypdfium2`.

Strategie:
- pypdfium2 extrahiert Text positionsgenau pro Seite
- Wir bauen aus Wort-Positionen Zeilen, dann Buchungsblöcke
- Jede Buchung hat eine Anker-Zeile mit "DD.MM.YYYY DD.MM.YYYY +/-BETRAG EUR"
- Davor: Empfänger + Verwendungszweck
"""
import re
import hashlib
from pathlib import Path
from collections import defaultdict

import pypdfium2 as pdfium

ANCHOR_RE = re.compile(
    r"(?P<head>.*?)\s{2,}"
    r"(?P<d1>\d{2}\.\d{2}\.\d{4})\s*"      # pdfplumber lässt manchmal Whitespace zwischen Datumsangaben weg
    r"(?P<d2>\d{2}\.\d{2}\.\d{4})\s+"
    r"(?P<sign>[+\-])(?P<num>[\d.]+,\d{2})\s*EUR\s*$"
)

BOOKING_TYPES = [
    "ECHTZEIT-UEBERWEISUNG", "ECHTZEIT-GUTSCHRIFT",
    "GUTSCHR. UEBERW. OEFF.KASSE", "GUTSCHR. UEBERW. DAUERAUFTR",
    "GUTSCHR. UEBERWEISUNG",
    "ONLINE-UEBERWEISUNG",
    "FOLGELASTSCHRIFT", "ERSTLASTSCHRIFT", "EINMAL LASTSCHRIFT",
    "SEPA-ELV-LASTSCHRIFT", "LS WIEDERGUTSCHRIFT",
    "KARTENZAHLUNG", "DIG. KARTE (ANDROID)",
    "BARGELDAUSZAHLUNG", "BARGELDEINZAHLUNG SB",
    "ENTGELTABSCHLUSS", "ABSCHLUSS",
    "UEBERTRAG (UEBERWEISUNG)", "UEBERTRAG (GUTSCHR. UEBERW)",
]

VERW_INDICATORS = [
    re.compile(r"\|\s*[A-Z]"),
    re.compile(r"\d{2}\.\d{2}\.\d{4}"),
    re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}"),
    re.compile(r"Debitk\."),
    re.compile(r"DATUM\s+\d"),
    re.compile(r"MRef:"),
    re.compile(r"Kd\-Nr\.:"),
    re.compile(r"Rg\-Nr\.:"),
    re.compile(r"Sparplanname"),
    re.compile(r"Ihr Einkauf bei"),
    re.compile(r"Wertstellung\s+\d"),
    re.compile(r"^\d{10,}"),
    re.compile(r"PP\.\d+\.PP"),
    re.compile(r"Abo \d"),
    re.compile(r"Boulevard Royal"),
    re.compile(r"^\d{4}\-\d{2}\b"),
    re.compile(r"Beitrag:"),
    re.compile(r"FideID:"),
    re.compile(r"siehe Anlage"),
    # Booking-Type Marker (häufig als alleinstehende Zeile direkt nach Anker)
    re.compile(r"^(FOLGELASTSCHRIFT|ERSTLASTSCHRIFT|EINMAL\s+LASTSCHRIFT|"
               r"KARTENZAHLUNG|ECHTZEIT[\-\s](?:UEBERWEISUNG|GUTSCHRIFT)|"
               r"ONLINE[\-\s]UEBERWEISUNG|GUTSCHR\.|UEBERTRAG|"
               r"SEPA[\-\s]?ELV[\-\s]LASTSCHRIFT|ELV[\-\s]LASTSCHRIFT|"
               r"BARGELDAUSZAHLUNG|BARGELDEINZAHLUNG|"
               r"ENTGELTABSCHLUSS|ABSCHLUSS|"
               r"LS\s+WIEDERGUTSCHRIFT|DIG\.\s+KARTE)\s*$"),
]


def _is_verw_line(line: str) -> bool:
    return any(p.search(line) for p in VERW_INDICATORS)


def _is_noise(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if "Druckansicht" in s and ("://" in s or re.match(r"\d{2}\.\d{2}\.\d{2},", s)):
        return True
    if "https://" in s or re.search(r"sparkasse-[a-z-]+\.de", s):
        return True
    if "BUCHUNG" in s and "WERTSTELLUNG" in s:
        return True
    if re.match(r"^\d{2}\.\d{2}\.\d{2},\s+\d{2}:\d{2}\s+Druckansicht", s):
        return True
    return False


def _parse_amount(sign: str, num: str) -> float:
    val = float(num.replace(".", "").replace(",", "."))
    return val if sign == "+" else -val


def _classify_block(block: list[str]) -> dict | None:
    """Klassifiziere einen Block von Zeilen zu einer Transaktion."""
    anchor_idx = None
    match = None
    for i, line in enumerate(block):
        m = ANCHOR_RE.search(line)
        if m:
            anchor_idx, match = i, m
            break
    if match is None:
        return None

    head = match.group("head").strip()
    pre = [l.strip() for l in block[:anchor_idx]]
    post = [l.strip() for l in block[anchor_idx + 1:]]

    empf_lines: list[str] = []
    verw_lines: list[str] = []
    in_empf = True
    for l in pre:
        if in_empf and _is_verw_line(l):
            in_empf = False
        if in_empf:
            empf_lines.append(l)
        else:
            verw_lines.append(l)

    if head:
        if _is_verw_line(head) or not in_empf:
            verw_lines.append(head)
        else:
            empf_lines.append(head)
    verw_lines.extend(post)

    empf = ""
    for i, l in enumerate(empf_lines):
        if i == 0:
            empf = l
        elif empf.endswith("-"):
            empf = empf[:-1] + l
        else:
            empf = empf + " " + l

    verw = " ".join(verw_lines).strip()

    booking_type = None
    for bt in BOOKING_TYPES:
        if bt in verw:
            booking_type = bt
            break
    if not booking_type and "SEPA-" in verw and "ELV-LASTSCHRIFT" in verw:
        booking_type = "SEPA-ELV-LASTSCHRIFT"

    return {
        "buchung": match.group("d1"),
        "wertstellung": match.group("d2"),
        "amount": round(_parse_amount(match.group("sign"), match.group("num")), 2),
        "empfaenger": empf.strip(),
        "verwendungszweck": verw,
        "booking_type": booking_type,
    }


def _extract_text_pypdfium(pdf_path: Path) -> str:
    """Hole sauberen Text-Stream aus PDF via pypdfium2."""
    parts = []
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        for page_idx in range(len(pdf)):
            page = pdf[page_idx]
            tp = page.get_textpage()
            try:
                parts.append(tp.get_text_range())
            finally:
                tp.close()
            page.close()
    finally:
        pdf.close()
    return "\n".join(parts)


def parse_pdf(pdf_path: str | Path) -> list[dict]:
    """Parse Sparkasse Druckansicht PDF, return list of transaction dicts.

    Layout (pypdfium2): Empfänger-Zeile(n), Verwendungszweck-Zeile(n),
    dann Anker-Zeile "DD.MM.YYYY DD.MM.YYYY ±N,NN EUR" am ENDE jedes
    Buchungsblocks. Blöcke folgen direkt aufeinander ohne Leerzeile.
    """
    pdf_path = Path(pdf_path)
    raw = _extract_text_pypdfium(pdf_path)

    # Normalisieren: Carriage Returns weg, Surrogate-Replacement-Chars zu Bindestrich
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    raw = raw.replace("\ufffe", "-").replace("\x02", "-")

    lines = raw.split("\n")

    # Vorgemerkte Buchungen oben überspringen bis "BUCHUNG WERTSTELLUNG"
    body_start = 0
    for i, line in enumerate(lines):
        if "BUCHUNG" in line and "WERTSTELLUNG" in line:
            body_start = i + 1
            break
    body = lines[body_start:]

    # Anker pypdfium-Format: "DD.MM.YYYY DD.MM.YYYY ±N,NN EUR" (optional führende Whitespace)
    anchor_re_simple = re.compile(
        r"^\s*(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})\s+([+\-])([\d.]+,\d{2})\s*EUR\s*\*?\s*$"
    )

    transactions: list[dict] = []
    buffer: list[str] = []
    for line in body:
        s = line.strip()
        if not s or _is_noise(line):
            continue

        m = anchor_re_simple.match(s)
        if m:
            # Buchung gefunden — buffer ist Empf + Verw, dieses Match ist der Anker
            d1, d2, sign, num = m.groups()
            amount = _parse_amount(sign, num)
            if amount == 0:
                buffer = []
                continue

            # Klassifiziere Zeilen in Empfänger vs Verwendungszweck
            empf_lines: list[str] = []
            verw_lines: list[str] = []
            in_empf = True
            for bl in buffer:
                if in_empf and _is_verw_line(bl):
                    in_empf = False
                if in_empf:
                    empf_lines.append(bl)
                else:
                    verw_lines.append(bl)

            # Empfänger zusammenkleben, Bindestrich-Trennungen heilen
            empf = ""
            for i, l in enumerate(empf_lines):
                if i == 0:
                    empf = l
                elif empf.endswith("-"):
                    empf = empf[:-1] + l
                else:
                    empf = empf + " " + l

            verw = " ".join(verw_lines).strip()

            # Booking-Type
            booking_type = None
            for bt in BOOKING_TYPES:
                if bt in verw:
                    booking_type = bt
                    break
            if not booking_type and "SEPA-" in verw and "ELV-LASTSCHRIFT" in verw:
                booking_type = "SEPA-ELV-LASTSCHRIFT"

            t = {
                "buchung": d1,
                "wertstellung": d2,
                "amount": round(amount, 2),
                "empfaenger": empf.strip(),
                "verwendungszweck": verw,
                "booking_type": booking_type,
            }
            t["tx_id"] = _make_id(t)
            transactions.append(t)
            buffer = []
        else:
            buffer.append(s)

    return transactions


def _make_id(t: dict) -> str:
    """Eindeutige ID zur Deduplizierung beim erneuten Import."""
    key = f"{t['buchung']}|{t['wertstellung']}|{t['amount']}|{t['empfaenger'][:40]}|{t['verwendungszweck'][:60]}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


if __name__ == "__main__":
    import sys
    import json
    pdf = sys.argv[1] if len(sys.argv) > 1 else "umsaetze.pdf"
    txs = parse_pdf(pdf)
    print(f"Parsed {len(txs)} transactions from {pdf}")
    print(f"Sum: {sum(t['amount'] for t in txs):.2f} EUR")
    print(json.dumps(txs[:3], ensure_ascii=False, indent=2))
