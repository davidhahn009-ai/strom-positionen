"""metrics.py – beschreibende Kennzahlen der Netto-Positionen (Version 1.1 der Seite).

Alle Kennzahlen beschreiben, wo eine Position im Vergleich zu ihrer eigenen
Vergangenheit steht. Sie sind keine Signale: Die eigene Auswertung (README)
fand keinen nachweisbaren Vorlauf der Positionen vor dem Preis.

Regeln:
- Rechnung auf einem lückenlosen Wochenraster (Freitag der Woche). Fehlende
  Wochen bleiben fehlend, nichts wird aufgefüllt.
- Ein Fenster darf nie über einen Einheitenwechsel reichen (Lots -> MWh am
  21.04.2023) und nie vor den Startpunkt seiner Reihe. Reihen mit "oth"
  beginnen erst am 30.05.2025, weil "oth" vorher oft unterdrückt war.
- In einem Fenster dürfen höchstens MAX_MISSING Wochen fehlen, sonst bleibt
  der Wert leer.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

import fetch

WEEKS_1Y = 52
WEEKS_3Y = 156
MAX_MISSING = 2
Z_MARK = 1.5
CHANGE_WEEKS = 12
OI_WEEKS = (4, 12)

# Reihen: Schlüssel -> (Beschriftung, Spalte der Netto-Position, Startpunkt, Gruppen für "je Akteur")
# "Je Akteur" gibt es nur brutto (Long + Short): Die Personenzahl zählt Long- und
# Short-Halter zusammen, ein Netto-Wert je Akteur beschriebe nichts Sinnvolles.
SERIES = {
    "spec": ("Finanzakteure (ifi + ifu + oth)", "spec_net", fetch.MAIN_START, ("ifi", "ifu", "oth")),
    "spec_ifi_ifu": ("Finanzakteure ohne Sonstige (ifi + ifu)", "spec_net_ifi_ifu", fetch.ROBUST_START, ("ifi", "ifu")),
    "ifi": ("Wertpapierfirmen und Kreditinstitute", "ifi_net", fetch.ROBUST_START, ("ifi",)),
    "ifu": ("Investmentfonds (inkl. Hedgefonds)", "ifu_net", fetch.ROBUST_START, ("ifu",)),
    "oth": ("Sonstige Finanzinstitute", "oth_net", fetch.MAIN_START, ("oth",)),
    "com": ("Kommerzielle Unternehmen", "com_net", fetch.ROBUST_START, ("com",)),
}
OI_GROUPS = ("ifi", "ifu", "oth", "com")  # Gesamtposition nur, wenn alle vier sichtbar sind
MAIN_SERIES = "spec"  # Hauptkennzahl: Summe der Finanzakteure
# Zwischen ifi und ifu springen gelegentlich große Blöcke (Umschichtungen in der
# Meldung). Ihre Einzelwerte bekommen deshalb keine Extremwert-Markierung,
# sondern einen Hinweis.
SPLIT_CAVEAT = {"ifi", "ifu"}
SPLIT_NOTE = ("Wegen Umschichtungen zwischen Wertpapierfirmen und Investmentfonds "
              "sind die Einzelwerte dieser Gruppe nur eingeschränkt aussagekräftig.")


# --------------------------------------------------------------------------
# Raster und Grundbausteine
# --------------------------------------------------------------------------

def to_grid(weekly):
    """Eine Zeile pro Woche (Freitag), fehlende Wochen als Leerzeilen.

    Dazu die Spalte "block": Nummer des Einheiten-Abschnitts. Sie wechselt,
    wenn sich die Einheit ändert; fehlende Wochen gehören zum Abschnitt davor.
    """
    ref = pd.to_datetime(weekly["ref_date"])
    friday = ref + pd.to_timedelta(4 - ref.dt.day_of_week, unit="D")
    grid = weekly.assign(ref_date=ref).set_index(friday)
    if not grid.index.is_unique:
        raise ValueError("zwei Stichtage in derselben Woche")
    grid = grid.reindex(pd.date_range(grid.index.min(), grid.index.max(), freq="7D"))
    unit = grid["unit"].ffill()
    grid["block"] = (unit != unit.shift()).cumsum().astype(float)
    return grid


def _window_ok(s, window, segment_start, block, max_missing=MAX_MISSING):
    """Wo darf eine Fenster-Kennzahl berechnet werden?"""
    count = s.rolling(window, min_periods=1).count()
    same_block = block.rolling(window, min_periods=1).min() == block.rolling(window, min_periods=1).max()
    window_start = s.index - pd.Timedelta(weeks=window - 1)
    return s.notna() & (count >= window - max_missing) & same_block & (window_start >= pd.Timestamp(segment_start))


def cot_index(s, window, segment_start, block, max_missing=MAX_MISSING):
    """(aktuell − Min) / (Max − Min) × 100 über die letzten `window` Wochen, inklusive aktueller."""
    roll = s.rolling(window, min_periods=1)
    lo, hi = roll.min(), roll.max()
    ok = _window_ok(s, window, segment_start, block, max_missing) & (hi > lo)
    return ((s - lo) / (hi - lo) * 100).where(ok)


def z_score(s, window, segment_start, block, max_missing=MAX_MISSING):
    """(aktuell − Mittel) / Standardabweichung über die letzten `window` Wochen, inklusive aktueller."""
    roll = s.rolling(window, min_periods=2)
    mean, std = roll.mean(), roll.std(ddof=1)
    ok = _window_ok(s, window, segment_start, block, max_missing) & (std > 0)
    return ((s - mean) / std).where(ok)


def change(s, weeks, segment_start, block):
    """Veränderung über `weeks` Wochen; beide Enden vorhanden und im selben Abschnitt."""
    before = s.shift(weeks)
    start = s.index - pd.Timedelta(weeks=weeks)
    ok = s.notna() & before.notna() & (block == block.shift(weeks)) & (start >= pd.Timestamp(segment_start))
    return (s - before).where(ok)


def divergence(d_position, d_price):
    """1, wenn die Vorzeichen verschieden sind, 0, wenn gleich; leer, wenn ein Wert fehlt oder 0 ist."""
    both = d_position.notna() & d_price.notna() & (d_position != 0) & (d_price != 0)
    return (np.sign(d_position) != np.sign(d_price)).astype(float).where(both)


# --------------------------------------------------------------------------
# Alle Kennzahlen
# --------------------------------------------------------------------------

def metrics_frame(weekly):
    """Kennzahlen je Woche auf dem Wochenraster."""
    grid = to_grid(weekly)
    block = grid["block"]
    out = pd.DataFrame(index=grid.index)
    out["ref_date"] = grid["ref_date"]

    price = grid["price_mean"].astype(float)
    out["price_d12"] = change(price, CHANGE_WEEKS, fetch.ROBUST_START, block)

    for key, (_, column, start, groups) in SERIES.items():
        s = grid[column].astype(float)
        out[f"{key}_net"] = s.where(s.index >= pd.Timestamp(start))
        out[f"{key}_cot52"] = cot_index(s, WEEKS_1Y, start, block)
        out[f"{key}_cot156"] = cot_index(s, WEEKS_3Y, start, block)
        out[f"{key}_z52"] = z_score(s, WEEKS_1Y, start, block)
        out[f"{key}_d12"] = change(s, CHANGE_WEEKS, start, block)
        out[f"{key}_divergence"] = divergence(out[f"{key}_d12"], out["price_d12"])

        # Durchschnitt je Akteur; nur wenn alle beteiligten Gruppen sichtbar sind
        gross = sum(grid[f"{g}_long"].astype(float) + grid[f"{g}_short"].astype(float) for g in groups)
        persons = sum(grid[f"{g}_persons"].astype(float) for g in groups)
        ok = (persons > 0) & (grid.index >= pd.Timestamp(start))
        out[f"{key}_persons"] = persons.where(ok)
        out[f"{key}_gross_per_actor"] = (gross / persons).where(ok)

    visible = pd.concat([grid[f"{g}_long"].notna() for g in OI_GROUPS], axis=1).all(axis=1)
    oi = grid["sum_long"].astype(float).where(visible & (grid["unit"] == "MWh"))
    out["oi"] = oi
    for weeks in OI_WEEKS:
        d = change(oi, weeks, fetch.ROBUST_START, block)
        out[f"oi_d{weeks}"] = d
        out[f"oi_d{weeks}_pct"] = d / oi.shift(weeks) * 100
    return out


def check(m):
    """Plausibilitätsprüfungen der Kennzahlen; liefert eine Liste harter Fehler."""
    failures = []
    for key, (_, _, start, _) in SERIES.items():
        for window, name in ((WEEKS_1Y, "cot52"), (WEEKS_3Y, "cot156")):
            col = m[f"{key}_{name}"]
            if ((col < 0) | (col > 100)).any():
                failures.append(f"{key}_{name}: COT-Index außerhalb 0–100")
            first_allowed = pd.Timestamp(start) + pd.Timedelta(weeks=window - 1)
            if col[col.index < first_allowed].notna().any():
                failures.append(f"{key}_{name}: Wert vor {first_allowed:%Y-%m-%d}, Fenster reicht über den Startpunkt")
        z = m[f"{key}_z52"]
        if np.isinf(z).any():
            failures.append(f"{key}_z52: unendlicher Z-Score")
        first_z = pd.Timestamp(start) + pd.Timedelta(weeks=WEEKS_1Y - 1)
        if z[z.index < first_z].notna().any():
            failures.append(f"{key}_z52: Wert vor {first_z:%Y-%m-%d}")
        per_actor = m[f"{key}_gross_per_actor"]
        if (per_actor < 0).any() or np.isinf(per_actor).any():
            failures.append(f"{key}: Bruttoposition je Akteur negativ oder unendlich")
        if (per_actor.notna() & ~(m[f"{key}_persons"] >= 5)).any():
            failures.append(f"{key}: Wert je Akteur ohne veröffentlichte Personenzahl")
        div = m[f"{key}_divergence"].dropna()
        if not div.isin([0.0, 1.0]).all():
            failures.append(f"{key}: Divergenz nicht 0/1")
    if (m["oi"] < 0).any():
        failures.append("Gesamtposition negativ")
    return failures


# --------------------------------------------------------------------------
# Für die Seite
# --------------------------------------------------------------------------

def _num(value, digits=None):
    if value is None or pd.isna(value) or (isinstance(value, float) and math.isinf(value)):
        return None
    value = float(value)
    return round(value, digits) if digits is not None else value


def site_metrics(weekly):
    m = metrics_frame(weekly)
    latest_ref = pd.to_datetime(weekly["ref_date"]).max()
    row = m[m["ref_date"] == latest_ref].iloc[0]
    rows = []
    for key, (label, _, start, groups) in SERIES.items():
        z = _num(row[f"{key}_z52"], 2)
        rows.append({
            "key": key,
            "label": label,
            "start": f"{start:%Y-%m-%d}",
            "net": _num(row[f"{key}_net"]),
            "cot52": _num(row[f"{key}_cot52"], 1),
            "cot156": _num(row[f"{key}_cot156"], 1),
            "z52": z,
            "z_marked": key not in SPLIT_CAVEAT and z is not None and abs(z) >= Z_MARK,
            "main": key == MAIN_SERIES,
            "note": SPLIT_NOTE if key in SPLIT_CAVEAT else None,
            "d12": _num(row[f"{key}_d12"]),
            "divergence": None if pd.isna(row[f"{key}_divergence"]) else bool(row[f"{key}_divergence"]),
            "persons": _num(row[f"{key}_persons"]),
            "gross_per_actor": _num(row[f"{key}_gross_per_actor"], 0),
        })
    hist = m[m["ref_date"].notna() & (m.index >= pd.Timestamp(fetch.ROBUST_START))]
    history = {"t": [int(pd.Timestamp(d).tz_localize("UTC").timestamp()) for d in hist["ref_date"]]}
    for col in ("spec_cot52", "spec_ifi_ifu_cot52", "spec_ifi_ifu_cot156", "spec_z52", "spec_ifi_ifu_z52"):
        history[col] = [_num(v, 2) for v in hist[col]]
    return {
        "ref_date": f"{latest_ref:%Y-%m-%d}",
        "price_d12": _num(row["price_d12"], 2),
        "rows": rows,
        "oi": {
            "total": _num(row["oi"]),
            **{f"d{w}": _num(row[f"oi_d{w}"]) for w in OI_WEEKS},
            **{f"d{w}_pct": _num(row[f"oi_d{w}_pct"], 1) for w in OI_WEEKS},
        },
        "history": history,
        "params": {"weeks_1y": WEEKS_1Y, "weeks_3y": WEEKS_3Y, "max_missing": MAX_MISSING,
                   "z_mark": Z_MARK, "change_weeks": CHANGE_WEEKS},
    }
