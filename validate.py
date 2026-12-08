"""validate.py – Prüfung der Wochentabelle vor dem Veröffentlichen.

Aufruf:
    python validate.py build/weekly.csv --previous site/data/weekly.csv --report build/report.json

Exit-Code 0: veröffentlichen. Exit-Code 1: nicht veröffentlichen, die alte
Seite bleibt stehen.

Harte Fehler sind Dinge, die auf kaputte Daten oder ein geändertes Format
hindeuten. Auffälligkeiten (z. B. eine unausgeglichene Woche) werden
veröffentlicht und nur gemeldet, damit die Seite sie kennzeichnen kann.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

import fetch
import metrics

MAX_AGE_DAYS = 14  # neuester Stichtag älter als das: Hinweis "Daten veraltet"
# Bekannte Altlast: am 18.03.2022 meldet das Register die Einheit "OTHER",
# mitten in der Lots-Zeit (Woche wird nicht ausgewertet und nicht angezeigt).
KNOWN_UNIT_EXCEPTIONS = ["2022-03-18"]
REQUIRED_COLUMNS = (
    ["ref_date", "regime", "unit_raw", "unit", "status", "pub_datetime_utc", "masked_groups",
     "sum_long", "sum_short", "imbalance", "spec_net", "spec_net_ifi_ifu", "days_since_prev",
     "price_window_start", "price_window_end", "price_n_days", "price_mean", "price_ref_day"]
    + [f"{g}_{k}" for g in fetch.GROUPS for k in ("long", "short", "net", "persons")]
    + ["flag_ref_not_friday", "flag_gap_before", "flag_oth_masked", "flag_unbalanced",
       "flag_amended", "flag_price_incomplete"]
)
WEEK_FLAGS = {
    "flag_unbalanced": "Long und Short gleichen sich nicht aus",
    "flag_oth_masked": "Gruppe oth unterdrückt",
    "flag_price_incomplete": "Preiswoche unvollständig",
    "flag_ref_not_friday": "Stichtag ist kein Freitag",
    "flag_gap_before": "Woche davor fehlt",
    "flag_amended": "geänderte Meldung (AMND)",
}


def load(path):
    return pd.read_csv(path, parse_dates=["ref_date", "price_window_end"])


def _dates(series):
    return [d.strftime("%Y-%m-%d") for d in series]


def _differs(a, b, tolerance=0.0):
    same = (a == b) | (a.isna() & b.isna())
    if tolerance:
        same |= (a - b).abs() <= tolerance
    return ~same


def diff_weeks(new, previous):
    """Bereits veröffentlichte Wochen, deren Werte sich geändert haben.

    Liefert je geänderter Woche: Stichtag, betroffene Gruppen, ob sich der
    Wochenpreis geändert hat, sowie Status und Veröffentlichungszeit laut
    Register (bei einer Nachmeldung ist das der Zeitpunkt der Änderung).
    """
    both = new.merge(previous, on="ref_date", suffixes=("", "_prev"))
    changes = []
    for _, row in both.iterrows():
        one = pd.DataFrame([row])
        groups = [
            g for g in fetch.GROUPS
            if any(_differs(one[f"{g}_{k}"], one[f"{g}_{k}_prev"]).iloc[0] for k in ("long", "short", "persons"))
        ]
        price = bool(_differs(one["price_mean"], one["price_mean_prev"], tolerance=1e-6).iloc[0])
        if groups or price:
            changes.append({
                "ref_date": f"{row['ref_date']:%Y-%m-%d}",
                "groups": groups,
                "price_changed": price,
                "status": row["status"],
                "register_pub_utc": row["pub_datetime_utc"],
                "previous_pub_utc": row["pub_datetime_utc_prev"],
            })
    return changes


def check(new, previous=None, today=None):
    """Prüft die neue Wochentabelle; liefert einen Bericht als dict."""
    today = today or date.today()
    failures, warnings = [], []

    missing = [c for c in REQUIRED_COLUMNS if c not in new.columns]
    if missing:
        return {"status": "fail", "failures": [f"Spalten fehlen: {missing}"], "warnings": [], "summary": {}}
    if new.empty:
        return {"status": "fail", "failures": ["Tabelle ist leer"], "warnings": [], "summary": {}}

    # --- harte Prüfungen: Format und Rechenregeln
    if not new["ref_date"].is_unique:
        failures.append(f"doppelte Stichtage: {_dates(new.loc[new['ref_date'].duplicated(), 'ref_date'])}")
    if not new["ref_date"].is_monotonic_increasing:
        failures.append("Stichtage nicht aufsteigend sortiert")

    unknown = new.loc[~new["unit"].isin(["MWh", "lots"]), ["ref_date", "unit_raw"]]
    unknown = unknown[~unknown["ref_date"].isin(pd.to_datetime(KNOWN_UNIT_EXCEPTIONS))]
    if len(unknown):
        failures.append(f"unbekannte Einheit: {sorted(set(unknown['unit_raw']))} ab {unknown['ref_date'].min():%Y-%m-%d}")
    wrong_unit = new[(new["regime"] != "lots") & (new["unit"] != "MWh")]
    if len(wrong_unit):
        failures.append(f"MWh-Zeitraum enthält andere Einheit: {_dates(wrong_unit['ref_date'])[:5]}")

    for g in fetch.GROUPS:
        visible = new[f"{g}_long"].notna()
        bad_net = visible & (new[f"{g}_net"] != new[f"{g}_long"] - new[f"{g}_short"])
        if bad_net.any():
            failures.append(f"{g}: Netto ≠ Long − Short in {int(bad_net.sum())} Wochen")
        partial = ~visible & new[[f"{g}_short", f"{g}_net", f"{g}_persons"]].notna().any(axis=1)
        if partial.any():
            failures.append(f"{g}: unterdrückte Gruppe nur teilweise leer in {int(partial.sum())} Wochen")
        too_few = new[f"{g}_persons"] < 5
        if too_few.any():
            failures.append(f"{g}: veröffentlichte Gruppe mit weniger als 5 Personen in {int(too_few.sum())} Wochen")

    if (new["price_window_end"] != new["ref_date"]).any():
        failures.append("Preisfenster endet nicht am Stichtag")
    complete = new["price_n_days"] == fetch.PRICE_WINDOW_DAYS
    if (complete != new["price_mean"].notna()).any():
        failures.append("Wochenpreis vorhanden, obwohl Tage fehlen (oder umgekehrt)")

    # --- Kennzahlen (nur wenn die Tabelle selbst in Ordnung ist)
    if not failures:
        try:
            failures += [f"Kennzahlen: {text}" for text in metrics.check(metrics.metrics_frame(new))]
        except Exception as exc:  # jede Ausnahme hier heißt: nicht veröffentlichen
            failures.append(f"Kennzahlen nicht berechenbar: {exc}")

    # --- Vergleich mit dem zuletzt veröffentlichten Stand
    new_weeks, changed = [], []
    if previous is not None and len(previous):
        lost = sorted(set(previous["ref_date"]) - set(new["ref_date"]))
        if lost:
            failures.append(f"{len(lost)} bereits veröffentlichte Stichtage fehlen, z. B. {lost[0]:%Y-%m-%d}")
        new_weeks = _dates(sorted(set(new["ref_date"]) - set(previous["ref_date"])))
        changed = [c["ref_date"] for c in diff_weeks(new, previous)]
        if changed:
            warnings.append(f"Werte bereits veröffentlichter Wochen geändert (Nachmeldung oder Korrektur): {changed}")

    # --- Auffälligkeiten: werden veröffentlicht, aber gemeldet
    latest = new.iloc[-1]
    age = (today - latest["ref_date"].date()).days
    if age > MAX_AGE_DAYS:
        warnings.append(f"neuester Stichtag {latest['ref_date']:%Y-%m-%d} ist {age} Tage alt")
    for week in new[new["ref_date"].isin(pd.to_datetime(new_weeks))].itertuples() if new_weeks else [latest]:
        notes = [text for flag, text in WEEK_FLAGS.items() if bool(getattr(week, flag))]
        if notes:
            warnings.append(f"Woche {week.ref_date:%Y-%m-%d}: " + "; ".join(notes))

    return {
        "status": "fail" if failures else "ok",
        "failures": failures,
        "warnings": warnings,
        "summary": {
            "rows": len(new),
            "first_ref_date": f"{new['ref_date'].min():%Y-%m-%d}",
            "latest_ref_date": f"{latest['ref_date']:%Y-%m-%d}",
            "latest_pub_datetime_utc": latest["pub_datetime_utc"],
            "new_weeks": new_weeks,
            "changed_weeks": changed,
            "checked_on": today.isoformat(),
        },
    }


def print_report(report):
    print(f"Prüfung: {'OK, veröffentlichen' if report['status'] == 'ok' else 'FEHLER, nicht veröffentlichen'}")
    for key, value in report["summary"].items():
        print(f"  {key}: {value}")
    for text in report["failures"]:
        print(f"  FEHLER:  {text}")
    for text in report["warnings"]:
        print(f"  Hinweis: {text}")


def main():
    parser = argparse.ArgumentParser(description="Wochentabelle vor dem Veröffentlichen prüfen")
    parser.add_argument("weekly", type=Path)
    parser.add_argument("--previous", type=Path, help="zuletzt veröffentlichte Wochentabelle")
    parser.add_argument("--report", type=Path, help="Bericht zusätzlich als JSON speichern")
    args = parser.parse_args()

    previous = load(args.previous) if args.previous and args.previous.exists() else None
    report = check(load(args.weekly), previous)
    print_report(report)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.exit(0 if report["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
