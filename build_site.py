"""build_site.py – baut die Daten der Wochenseite in site/.

Aufruf (nach fetch.py und validate.py):
    python build_site.py build/weekly.csv

Was passiert:
1. Die neue Wochentabelle wird noch einmal geprüft (validate.check). Bei einem
   harten Fehler bricht das Skript ab, die Seite bleibt unverändert.
2. Geänderte Werte bereits veröffentlichter Wochen werden mit dem
   Prüfdatum an site/data/changes.json angehängt.
3. Die Tabelle wird als site/data/weekly.csv abgelegt (Vergleichsstand für
   den nächsten Lauf) und als site/data/site.js für die Seite aufbereitet.

Die Seite selbst (site/index.html, site/app.js, site/style.css) ist von Hand
geschrieben und liest nur site/data/site.js.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from datetime import date
from pathlib import Path

import pandas as pd

import fetch
import metrics
import validate

ROOT = Path(__file__).resolve().parent
SITE_DIR = ROOT / "site"
# Ziel der README-Links auf der Seite. Lokal liegt die README eine Ebene höher;
# auf GitHub Pages wird nur site/ veröffentlicht, dort übergibt die Action
# --repo-url mit der Adresse des Repositorys.
REPO_URL = "../README.md"

GROUP_LABELS = {
    "ifi": "Wertpapierfirmen und Kreditinstitute",
    "ifu": "Investmentfonds (inkl. Hedgefonds)",
    "oth": "Sonstige Finanzinstitute",
    "com": "Kommerzielle Unternehmen",
    "ope": "Betreiber mit Emissions-Compliance-Pflichten",
}
CHART_START = fetch.ROBUST_START  # ab hier MWh; die Lots-Zeit wird nicht gezeigt


def _num(value):
    """Zahl für JSON; fehlende Werte werden null, nicht 0."""
    if value is None or (isinstance(value, float) and math.isnan(value)) or pd.isna(value):
        return None
    return float(value) if isinstance(value, float) and not float(value).is_integer() else int(value)


def _ts(day):
    """Stichtag als Unix-Sekunden, 00:00 UTC (die Seite zeigt Daten in UTC an)."""
    return int(pd.Timestamp(day).tz_localize("UTC").timestamp())


def latest_table(weekly):
    """Tabelle "Diese Woche": je Gruppe die Werte des neuesten Stichtags."""
    latest, before = weekly.iloc[-1], weekly.iloc[-2]
    regular = 6 <= latest["days_since_prev"] <= 8
    rows = []
    for g in fetch.GROUPS:
        visible = pd.notna(latest[f"{g}_long"])
        delta = latest[f"{g}_net"] - before[f"{g}_net"] if visible and regular else None
        rows.append({
            "group": g,
            "label": GROUP_LABELS[g],
            "visible": bool(visible),
            "long": _num(latest[f"{g}_long"]),
            "short": _num(latest[f"{g}_short"]),
            "net": _num(latest[f"{g}_net"]),
            "net_change": _num(delta),
            "persons": _num(latest[f"{g}_persons"]),
        })
    spec_delta = latest["spec_net"] - before["spec_net"] if regular else None
    return {
        "ref_date": f"{latest['ref_date']:%Y-%m-%d}",
        "prev_ref_date": f"{before['ref_date']:%Y-%m-%d}",
        "regular_week": bool(regular),
        "pub_utc": latest["pub_datetime_utc"],
        "status": latest["status"],
        "flags": [text for flag, text in validate.WEEK_FLAGS.items() if bool(latest[flag])],
        "groups": rows,
        "speculators": {"net": _num(latest["spec_net"]), "net_change": _num(spec_delta)},
        "price_mean": _num(latest["price_mean"]),
        "price_ref_day": _num(latest["price_ref_day"]),
        "price_window_start": f"{pd.Timestamp(latest['price_window_start']):%Y-%m-%d}",
    }


def chart_series(weekly):
    """Zeitreihen ab dem MWh-Zeitraum, als Spalten für uPlot."""
    w = weekly[weekly["ref_date"] >= pd.Timestamp(CHART_START)]
    out = {"t": [_ts(d) for d in w["ref_date"]]}
    for g in ("ifi", "ifu", "oth", "com"):
        out[f"{g}_net"] = [_num(v) for v in w[f"{g}_net"]]
        out[f"{g}_persons"] = [_num(v) for v in w[f"{g}_persons"]]
    out["spec_net"] = [_num(v) for v in w["spec_net"]]
    out["price_mean"] = [_num(v) for v in w["price_mean"]]
    out["price_ref_day"] = [_num(v) for v in w["price_ref_day"]]
    out["flags"] = [
        [text for flag, text in validate.WEEK_FLAGS.items() if bool(row[flag])]
        for _, row in w.iterrows()
    ]
    return out


def update_changes(weekly, previous, changes_path, today):
    """Hängt neu festgestellte Änderungen an die Änderungsliste an."""
    log = json.loads(changes_path.read_text(encoding="utf-8")) if changes_path.exists() else []
    if previous is not None:
        for change in validate.diff_weeks(weekly, previous):
            entry = {"detected_on": today.isoformat(), **change}
            entry["groups"] = [{"group": g, "label": GROUP_LABELS[g]} for g in change["groups"]]
            log.append(entry)
    return log


def build(weekly_path, site_dir=SITE_DIR, today=None, repo_url=REPO_URL):
    today = today or date.today()
    data_dir = Path(site_dir) / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    published = data_dir / "weekly.csv"

    weekly = validate.load(weekly_path)
    previous = validate.load(published) if published.exists() else None
    report = validate.check(weekly, previous, today=today)
    if report["status"] != "ok":
        validate.print_report(report)
        raise SystemExit("Prüfung fehlgeschlagen: Seite bleibt unverändert.")

    changes = update_changes(weekly, previous, data_dir / "changes.json", today)
    site = {
        "built_on": today.isoformat(),
        "groups": {g: GROUP_LABELS[g] for g in fetch.GROUPS},
        "main_start": f"{fetch.MAIN_START:%Y-%m-%d}",
        "chart_start": f"{CHART_START:%Y-%m-%d}",
        "repo_url": repo_url,
        "latest": latest_table(weekly),
        "series": chart_series(weekly),
        "changes": changes,
        "metrics": metrics.site_metrics(weekly),
        "warnings": report["warnings"],
    }

    # Erst alles berechnen, dann schreiben: bricht etwas ab, bleibt der alte Stand.
    (data_dir / "changes.json").write_text(json.dumps(changes, indent=2, ensure_ascii=False), encoding="utf-8")
    (data_dir / "site.js").write_text(
        "// Automatisch erzeugt von build_site.py – nicht von Hand ändern.\n"
        "window.SITE_DATA = " + json.dumps(site, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + ";\n",
        encoding="utf-8",
    )
    if Path(weekly_path).resolve() != published.resolve():
        shutil.copyfile(weekly_path, published)
    return report


def main():
    parser = argparse.ArgumentParser(description="Daten der Wochenseite bauen")
    parser.add_argument("weekly", type=Path, help="geprüfte Wochentabelle, z. B. build/weekly.csv")
    parser.add_argument("--site", type=Path, default=SITE_DIR)
    parser.add_argument("--repo-url", default=REPO_URL,
                        help="Ziel der README-Links, z. B. https://github.com/<konto>/<repo>#readme")
    args = parser.parse_args()
    if not (args.repo_url.startswith("https://") or args.repo_url == REPO_URL):
        parser.error("--repo-url muss mit https:// beginnen")
    report = build(args.weekly, args.site, repo_url=args.repo_url)
    validate.print_report(report)
    print(f"Seite gebaut: {args.site / 'index.html'}")


if __name__ == "__main__":
    sys.exit(main())
