"""FinTS spike: fetch accounts and transactions from a German bank.

Bank code, server URL and product ID come from data/fints_config.json (not in git):
    {"blz": "<bank code>", "server": "<FinTS PIN/TAN URL>", "product_id": "<registered id>"}
Environment variables FINTS_BLZ, FINTS_SERVER, FINTS_PRODUCT_ID override it.

Run interactively in your own terminal (asks for login name and PIN, PIN is echoed):
    .venv\\Scripts\\python.exe spikes\\fints_spike.py

Writes data/fints_spike.json (transactions) and data/fints_client_state.bin
(client state without PIN, lets later runs skip the TAN within the SCA window).
"""
import datetime
import json
import logging
import os
import sys
import time
from pathlib import Path

from fints.client import FinTS3PinTanClient, NeedTANResponse
from fints.formals import CUSTOMER_ID_ANONYMOUS
from fints.utils import minimal_interactive_cli_bootstrap

PUSH_TAN = "923"
DAYS_BACK = int(os.environ.get("FINTS_DAYS", "365"))
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CONFIG_FILE = DATA_DIR / "fints_config.json"
STATE_FILE = DATA_DIR / "fints_client_state.bin"
OUT_FILE = DATA_DIR / "fints_spike.json"
RESPONSE_FILE = DATA_DIR / "fints_responses.txt"


def resolve_tan(client, response):
    while isinstance(response, NeedTANResponse):
        if response.decoupled:
            print(">> Bitte den Auftrag in der S-pushTAN-App freigeben ...")
            time.sleep(3)
            response = client.send_tan(response, "")
        else:
            print(response.challenge)
            response = client.send_tan(response, input("TAN: ").strip())
    return response


def to_jsonable(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if hasattr(value, "amount") and hasattr(value, "currency"):
        return {"amount": str(value.amount), "currency": value.currency}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def load_config():
    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    for key in ("blz", "server", "product_id"):
        config[key] = os.environ.get(f"FINTS_{key.upper()}") or config.get(key)
    missing = [key for key, value in config.items() if not value]
    if missing:
        sys.exit(f"Missing FinTS config: {', '.join(missing)} (see {CONFIG_FILE}).")
    return config


def show_bank_responses(client):
    """Print every bank response code; python-fints stays silent during dialog setup."""
    process = client._process_response

    def wrapper(dialog, segment, response):
        print(f"  Bank: {response.code} {response.text} {response.reference_element or ''} {response.parameters or ''}")
        return process(dialog, segment, response)

    client._process_response = wrapper


def save_bank_messages(client):
    """Write every message received from the bank to RESPONSE_FILE (requests hold the PIN, so
    only answers are kept)."""
    RESPONSE_FILE.write_text("", encoding="utf-8")
    connection = client.connection
    send = connection.send

    def wrapper(message):
        answer = send(message)
        with RESPONSE_FILE.open("a", encoding="utf-8") as out:
            out.write(repr(answer) + "\n\n")
        return answer

    connection.send = wrapper


def fetch_bank_parameters(config):
    """Without bank parameters python-fints sends the first dialog without HKTAN, which the
    Sparkasse rejects for real users (9050) without sending its parameters. An anonymous
    dialog (no PIN, no signature) returns them."""
    anonymous = FinTS3PinTanClient(config["blz"], CUSTOMER_ID_ANONYMOUS, None, config["server"],
                                   product_id=config["product_id"])
    with anonymous:
        pass
    return anonymous.deconstruct(including_private=False)


def main():
    config = load_config()
    if os.environ.get("FINTS_DEBUG"):
        logging.basicConfig(level=logging.DEBUG)

    user = input("Anmeldename (Online-Banking): ").strip()
    pin = input("PIN: ").strip()
    state = STATE_FILE.read_bytes() if STATE_FILE.exists() else fetch_bank_parameters(config)

    client = FinTS3PinTanClient(config["blz"], user, pin, config["server"],
                                product_id=config["product_id"], from_data=state)
    if not client.allowed_security_functions:
        client.allowed_security_functions = [PUSH_TAN]
        client.set_tan_mechanism(PUSH_TAN)
    show_bank_responses(client)
    save_bank_messages(client)
    odd = [hex(ord(ch)) for ch in user if not ch.isascii() or not ch.isprintable()]
    print(f"  Anmeldename: {len(user)} Zeichen, nur Ziffern: {user.isdigit()}, unsichtbare/Sonderzeichen: {odd or 'keine'}")
    minimal_interactive_cli_bootstrap(client)

    result = {"server": config["server"], "accounts": []}
    with client:
        if client.init_tan_response:
            print("Login braucht Freigabe.")
            resolve_tan(client, client.init_tan_response)

        accounts = resolve_tan(client, client.get_sepa_accounts())
        print(f"{len(accounts)} Konten gefunden.")
        start = datetime.date.today() - datetime.timedelta(days=DAYS_BACK)
        for account in accounts:
            print(f"- {account.iban}  ({account.accountnumber})")
            try:
                balance = resolve_tan(client, client.get_balance(account))
            except Exception as exc:  # noqa: BLE001 - spike: report and continue
                balance = f"error: {exc}"
            transactions = resolve_tan(client, client.get_transactions(account, start_date=start))
            rows = [{k: to_jsonable(v) for k, v in t.data.items()} for t in transactions]
            print(f"  Saldo: {balance}  |  {len(rows)} Umsaetze seit {start}")
            for row in rows[-3:]:
                print(f"    {row.get('date')}  {row.get('amount')}  {row.get('applicant_name')}")
            result["accounts"].append({
                "iban": account.iban,
                "number": account.accountnumber,
                "balance": str(balance),
                "transactions": rows,
            })

    DATA_DIR.mkdir(exist_ok=True)
    STATE_FILE.write_bytes(client.deconstruct(including_private=False))
    tmp = OUT_FILE.with_suffix(".json.neu")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, OUT_FILE)
    print(f"Gespeichert: {OUT_FILE}")


if __name__ == "__main__":
    main()
