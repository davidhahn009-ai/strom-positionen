"""fetch.py – Datenpipeline des Lernprojekts.

Ablauf:
1. ESMA-Wochenpositionen (MiFID II Art. 58) für den EEX German Power Base Future
   (Produktcode DEBM) laden.
2. SMARD-Day-Ahead-Preise DE/LU (Filter 4169, Tageswerte) laden.
3. Beide Rohantworten unverändert in data/raw/ ablegen (Cache).
4. Daraus data/clean/weekly.csv bauen: eine Zeile pro Stichtag.

Aufruf:
    python fetch.py            # nutzt den Cache, lädt nur Fehlendes
    python fetch.py --refresh  # lädt ESMA, SMARD-Index und laufende Jahre neu

Achtung: Ohne --out wird data/clean/weekly.csv überschrieben, der eingefrorene
Stand der Analyse. Der Wochenbetrieb schreibt deshalb woanders hin:
    python fetch.py --refresh --raw-dir build/raw --out build/weekly.csv
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

# --------------------------------------------------------------------------
# Konstanten
# --------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
CLEAN_DIR = ROOT / "data" / "clean"
WEEKLY_CSV = CLEAN_DIR / "weekly.csv"

ESMA_URL = "https://registers.esma.europa.eu/solr/esma_registers_coder58/select"
ESMA_PARAMS = {
    "q": "wp_vpcode:DEBM",
    "rows": 5000,
    "wt": "json",
    "sort": "wp_refdt asc, id asc",
}
ESMA_RAW = RAW_DIR / "esma_debm.json"

SMARD_BASE = "https://www.smard.de/app/chart_data/4169/DE-LU"
SMARD_INDEX_RAW = RAW_DIR / "smard_4169_DE-LU_index_day.json"

USER_AGENT = "strom-lernprojekt/0.1 (educational; low volume)"
PAUSE_SECONDS = 2.0  # Pause zwischen zwei echten Abfragen
BERLIN = ZoneInfo("Europe/Berlin")

# Positionsgruppen laut MiFID II Art. 58(4)
GROUPS = ["ifi", "ifu", "oth", "com", "ope"]

# Aufbau der Wert-Arrays (in Schritt 1 geprüft). Ändert ESMA das Format,
# soll das Parsing laut scheitern statt still falsche Zahlen zu liefern.
EXPECTED_POS_NAME = (
    ["Number of positions"] * 3
    + ["Changes since last report"] * 3
    + ["Percentage of open interest"] * 3
    + ["Number of persons holding a position in each category"]
)
EXPECTED_POS_CAT = ["RISKR", "OTHER", "TOTAL"] * 3
IDX_TOTAL = 2    # Positionsmenge TOTAL (= RISKR + OTHER)
IDX_PERSONS = 9  # Personenzahl, nur im Long-Array
MASKED = "."     # Gruppe mit weniger als 5 Personen: nicht veröffentlicht

UNIT_MAP = {"MWh": "MWh", "MWHO": "MWh", "LOTS": "lots"}

# Analysefenster (mit dem Projektinhaber abgestimmt)
ROBUST_START = date(2023, 4, 21)  # ab hier Einheit MWh
MAIN_START = date(2025, 5, 30)    # ab hier alle Gruppen sichtbar

# Long und Short müssen sich über alle Gruppen aufheben. Die Werte sind
# abgeschnittene Dezimalzahlen, daher eine kleine Toleranz.
BALANCE_TOLERANCE = 10

PRICE_WINDOW_DAYS = 7  # Preiswoche: 7 Liefertage, die AM Stichtag enden


# --------------------------------------------------------------------------
# Laden mit Cache
# --------------------------------------------------------------------------

_last_request_time = 0.0


def fetch_cached(url, path, params=None, refresh=False, session=None):
    """Liefert den Inhalt von `path`; lädt nur, wenn die Datei fehlt.

    Die Antwort wird byteweise unverändert gespeichert. Zwischen zwei echten
    Abfragen liegt eine Pause, damit die Server nicht belastet werden.
    """
    global _last_request_time
    path = Path(path)
    if path.exists() and not refresh:
        return path.read_bytes()

    wait = PAUSE_SECONDS - (time.monotonic() - _last_request_time)
    if wait > 0:
        time.sleep(wait)
    getter = session or requests
    response = getter.get(
        url, params=params, headers={"User-Agent": USER_AGENT}, timeout=60
    )
    _last_request_time = time.monotonic()
    response.raise_for_status()

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    _log_fetch(path, response.url, len(response.content))
    print(f"  geladen: {path.name} ({len(response.content):,} Bytes)")
    return response.content


def _log_fetch(path, url, size):
    """Notiert in data/raw/manifest.json, wann welche Datei geladen wurde."""
    manifest_path = path.parent / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[path.name] = {
        "url": url,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "bytes": size,
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )


# --------------------------------------------------------------------------
# ESMA: Parsing
# --------------------------------------------------------------------------

def validate_layout(doc):
    """Prüft, dass die Array-Beschriftung dem erwarteten Aufbau entspricht."""
    if doc.get("wp_pos_name") != EXPECTED_POS_NAME or doc.get("wp_pos_cat") != EXPECTED_POS_CAT:
        raise ValueError(
            f"Unerwarteter Array-Aufbau im Datensatz {doc.get('id')}: "
            "wp_pos_name / wp_pos_cat weichen vom geprüften Format ab."
        )


def parse_group(doc, group):
    """Long, Short, Netto (TOTAL) und Personenzahl einer Gruppe.

    Steht bei der Personenzahl ein Punkt, ist die Gruppe nicht veröffentlicht
    (weniger als 5 Personen). Ihre Positionen stehen dann auf 0, existieren
    aber. Deshalb liefern wir "fehlt" (None) und nicht 0.
    """
    long_arr = doc[f"wp_{group}_lo"]
    short_arr = doc[f"wp_{group}_sh"]
    persons_raw = long_arr[IDX_PERSONS]
    if persons_raw == MASKED:
        return {"long": None, "short": None, "net": None, "persons": None}
    long_total = int(long_arr[IDX_TOTAL])
    short_total = int(short_arr[IDX_TOTAL])
    return {
        "long": long_total,
        "short": short_total,
        "net": long_total - short_total,
        "persons": int(persons_raw),
    }


def parse_ref_date(doc):
    """Stichtag als reines Datum. Die Uhrzeit ist immer 00:00:00Z."""
    raw = doc["wp_refdt"]
    if not raw.endswith("T00:00:00Z"):
        raise ValueError(f"wp_refdt mit unerwarteter Uhrzeit: {raw}")
    return date.fromisoformat(raw[:10])


def regime_for(ref_date):
    """Datenregime nach Stichtag (siehe README)."""
    if ref_date < ROBUST_START:
        return "lots"
    if ref_date < MAIN_START:
        return "mwh_early"
    return "mwh_main"


def parse_esma(docs, report_type="COMB"):
    """Macht aus den Register-Datensätzen eine Tabelle: eine Zeile pro Stichtag."""
    rows = []
    for doc in docs:
        if doc.get("entity_type") != "weekly_pos" or doc.get("wp_rptype") != report_type:
            continue
        validate_layout(doc)
        ref_date = parse_ref_date(doc)
        row = {
            "ref_date": ref_date,
            "ref_weekday": ref_date.strftime("%a"),
            "regime": regime_for(ref_date),
            "unit_raw": doc["wp_munit"],
            "unit": UNIT_MAP.get(doc["wp_munit"], "unknown"),
            "status": doc["wp_sts"],
            "pub_datetime_utc": doc["wp_pubdt"],
        }
        masked = []
        sum_long = 0
        sum_short = 0
        for group in GROUPS:
            values = parse_group(doc, group)
            for key, value in values.items():
                row[f"{group}_{key}"] = value
            if values["long"] is None:
                masked.append(group)
            else:
                sum_long += values["long"]
                sum_short += values["short"]
        row["masked_groups"] = ",".join(masked)
        row["sum_long"] = sum_long
        row["sum_short"] = sum_short
        row["imbalance"] = sum_long - sum_short
        rows.append(row)

    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError(f"Keine Datensätze mit Berichtstyp {report_type} gefunden.")

    duplicated = df.loc[df["ref_date"].duplicated(), "ref_date"].tolist()
    if duplicated:
        raise ValueError(f"Mehrere Datensätze pro Stichtag: {duplicated}")

    df = df.sort_values("ref_date").reset_index(drop=True)

    # Ganzzahlen mit Lücken (pandas-Typ Int64), damit 123 nicht zu 123.0 wird
    for group in GROUPS:
        for key in ("long", "short", "net", "persons"):
            df[f"{group}_{key}"] = df[f"{group}_{key}"].astype("Int64")

    # Spekulanten: ifi + ifu + oth. Ist oth nicht veröffentlicht, bleibt die
    # Summe leer; für das Robustheitsfenster gibt es ifi + ifu ohne oth.
    df["spec_net"] = df["ifi_net"] + df["ifu_net"] + df["oth_net"]
    df["spec_net_ifi_ifu"] = df["ifi_net"] + df["ifu_net"]

    ref_dates = pd.to_datetime(df["ref_date"])
    df["days_since_prev"] = ref_dates.diff().dt.days.astype("Int64")

    df["flag_ref_not_friday"] = df["ref_weekday"] != "Fri"
    df["flag_gap_before"] = (df["days_since_prev"] > 8).fillna(False).astype(bool)
    df["flag_oth_masked"] = df["oth_long"].isna()
    df["flag_unbalanced"] = df["imbalance"].abs() > BALANCE_TOLERANCE
    df["flag_amended"] = df["status"] != "NEWT"
    return df


# --------------------------------------------------------------------------
# SMARD: Parsing und Preisfenster
# --------------------------------------------------------------------------

def smard_ms_to_berlin_date(ms):
    """SMARD-Zeitstempel (ms seit 1970, UTC) -> Kalendertag in deutscher Zeit.

    Tageswerte beginnen um 00:00 Uhr deutscher Zeit. Als UTC gelesen wäre das
    23:00 oder 22:00 Uhr am Vortag, also ein falsches Datum.
    """
    local = datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(BERLIN)
    if (local.hour, local.minute, local.second) != (0, 0, 0):
        raise ValueError(f"Tageswert beginnt nicht um Mitternacht deutscher Zeit: {ms}")
    return local.date()


def parse_smard_days(payloads):
    """Fasst die Tagesdateien zu einer Reihe Datum -> Preis (EUR/MWh) zusammen.

    Fehlende Werte (null) bleiben fehlend.
    """
    prices = {}
    for payload in payloads:
        for ms, value in payload["series"]:
            day = smard_ms_to_berlin_date(ms)
            price = float("nan") if value is None else float(value)
            if day in prices and pd.notna(prices[day]) and pd.notna(price) and prices[day] != price:
                raise ValueError(f"Widersprüchliche Preise für {day}")
            if day not in prices or pd.isna(prices[day]):
                prices[day] = price
    return pd.Series(prices, dtype="float64").sort_index()


def hours_in_local_day(day):
    """Stunden eines Kalendertags in deutscher Zeit: 24, bei Zeitumstellung 23 oder 25."""
    start = datetime(day.year, day.month, day.day, tzinfo=BERLIN)
    next_day = day + timedelta(days=1)
    end = datetime(next_day.year, next_day.month, next_day.day, tzinfo=BERLIN)
    # Über die Zeitstempel rechnen: die Differenz zweier Zeitpunkte derselben
    # Zeitzone ignoriert in Python die Zeitumstellung.
    return round((end.timestamp() - start.timestamp()) / 3600)


def price_window(ref_date, daily_prices):
    """Preisfenster eines Stichtags: die 7 Liefertage, die am Stichtag enden.

    Freitag-Stichtag: Samstag bis Freitag. Donnerstag-Stichtag: Freitag bis
    Donnerstag. So liegt kein Preistag nach der Positions-Momentaufnahme.
    Der Mittelwert ist nach Stunden gewichtet (Stundenmittel). Fehlt ein Tag,
    bleibt der Wochenpreis leer.
    """
    days = [ref_date - timedelta(days=offset) for offset in range(PRICE_WINDOW_DAYS - 1, -1, -1)]
    values = [daily_prices.get(day, float("nan")) for day in days]
    n_available = sum(pd.notna(value) for value in values)
    if n_available == PRICE_WINDOW_DAYS:
        weights = [hours_in_local_day(day) for day in days]
        mean = sum(v * w for v, w in zip(values, weights)) / sum(weights)
    else:
        mean = float("nan")
    return {
        "price_window_start": days[0],
        "price_window_end": days[-1],
        "price_n_days": n_available,
        "price_mean": mean,
        "price_ref_day": values[-1],
    }


def add_prices(weekly, daily_prices):
    """Hängt Wochenpreis und Kontrollpreis an die Positionstabelle an."""
    windows = pd.DataFrame([price_window(d, daily_prices) for d in weekly["ref_date"]])
    out = pd.concat([weekly.reset_index(drop=True), windows], axis=1)
    out["price_mean"] = out["price_mean"].round(4)
    out["flag_price_incomplete"] = out["price_n_days"] < PRICE_WINDOW_DAYS
    return out


def chunk_is_final(next_chunk_ms, fetched_at_utc):
    """True, wenn eine SMARD-Datei erst nach dem Ende ihres Zeitraums geladen wurde.

    Eine Jahresdatei ändert sich, solange ihr Jahr läuft. Nur wenn sie nach
    dem Beginn der nächsten Datei geladen wurde, ist sie vollständig und muss
    nie wieder abgefragt werden. Die neueste Datei (kein Nachfolger) ist nie
    vollständig.
    """
    if next_chunk_ms is None or fetched_at_utc is None:
        return False
    fetched = datetime.fromisoformat(fetched_at_utc)
    return fetched.timestamp() * 1000 >= next_chunk_ms


def select_smard_chunks(index_timestamps, first_day, last_day):
    """Wählt die Jahresdateien aus, die den Zeitraum first_day..last_day abdecken."""
    stamps = sorted(index_timestamps)
    starts = [smard_ms_to_berlin_date(ms) for ms in stamps]
    chosen = []
    for i, (ms, start) in enumerate(zip(stamps, starts)):
        next_start = starts[i + 1] if i + 1 < len(starts) else date.max
        if start <= last_day and next_start > first_day:
            chosen.append(ms)
    return chosen


# --------------------------------------------------------------------------
# Ablauf
# --------------------------------------------------------------------------

def read_manifest(raw_dir):
    path = Path(raw_dir) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_esma_docs(raw_dir=RAW_DIR, refresh=False, session=None):
    path = Path(raw_dir) / ESMA_RAW.name
    raw = fetch_cached(ESMA_URL, path, params=ESMA_PARAMS, refresh=refresh, session=session)
    response = json.loads(raw)["response"]
    if response["numFound"] != len(response["docs"]):
        raise ValueError(
            f"ESMA meldet {response['numFound']} Datensätze, geliefert wurden "
            f"{len(response['docs'])}. Die Abfrage müsste seitenweise laufen."
        )
    return response["docs"]


def load_smard_daily(first_day, last_day, raw_dir=RAW_DIR, refresh=False, session=None):
    raw_dir = Path(raw_dir)
    index_raw = fetch_cached(
        f"{SMARD_BASE}/index_day.json", raw_dir / SMARD_INDEX_RAW.name, refresh=refresh, session=session
    )
    timestamps = sorted(json.loads(index_raw)["timestamps"])
    chunks = select_smard_chunks(timestamps, first_day, last_day)
    manifest = read_manifest(raw_dir)
    payloads = []
    for ms in chunks:
        name = f"smard_4169_DE-LU_day_{ms}.json"
        position = timestamps.index(ms)
        next_ms = timestamps[position + 1] if position + 1 < len(timestamps) else None
        fetched_at = manifest.get(name, {}).get("fetched_at_utc")
        # Nur Dateien neu laden, deren Jahr beim letzten Abruf noch lief.
        # So kommen nach Neujahr auch die letzten Dezembertage des Vorjahres an.
        raw = fetch_cached(
            f"{SMARD_BASE}/4169_DE-LU_day_{ms}.json",
            raw_dir / name,
            refresh=refresh and not chunk_is_final(next_ms, fetched_at),
            session=session,
        )
        payloads.append(json.loads(raw))
    return parse_smard_days(payloads)


def build_weekly(refresh=False, raw_dir=RAW_DIR):
    session = requests.Session()
    print("ESMA-Positionen ...")
    positions = parse_esma(load_esma_docs(raw_dir=raw_dir, refresh=refresh, session=session))
    first_day = positions["ref_date"].min() - timedelta(days=PRICE_WINDOW_DAYS - 1)
    last_day = positions["ref_date"].max()
    print("SMARD-Preise ...")
    daily = load_smard_daily(first_day, last_day, raw_dir=raw_dir, refresh=refresh, session=session)
    return add_prices(positions, daily)


def summarize(weekly, out_path=WEEKLY_CSV):
    main = weekly[weekly["regime"] == "mwh_main"]
    print(f"\n{out_path}: {len(weekly)} Zeilen, {len(weekly.columns)} Spalten")
    print(f"Zeitraum: {weekly['ref_date'].min()} bis {weekly['ref_date'].max()}")
    print("Regime:", weekly["regime"].value_counts().to_dict())
    flags = [c for c in weekly.columns if c.startswith("flag_")]
    print("Flags gesamt:      ", {c: int(weekly[c].sum()) for c in flags})
    print("Flags Hauptfenster:", {c: int(main[c].sum()) for c in flags})


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="ESMA, SMARD-Index und noch nicht abgeschlossene SMARD-Jahre neu laden",
    )
    parser.add_argument(
        "--out", type=Path, default=WEEKLY_CSV,
        help="Zieldatei der Wochentabelle (Standard: data/clean/weekly.csv, der Analysestand)",
    )
    parser.add_argument(
        "--raw-dir", type=Path, default=RAW_DIR,
        help="Ordner für die Rohantworten (Standard: data/raw)",
    )
    args = parser.parse_args()

    weekly = build_weekly(refresh=args.refresh, raw_dir=args.raw_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    weekly.to_csv(args.out, index=False)
    summarize(weekly, args.out)


if __name__ == "__main__":
    main()
