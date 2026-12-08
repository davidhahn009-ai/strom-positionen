"""Tests für metrics.py: kleine Beispiele zum Nachrechnen und Regeln für Lücken und Einheiten."""

import math

import numpy as np
import pandas as pd
import pytest

import fetch
import metrics
import validate


def weekly_series(values, start="2025-01-03"):
    index = pd.date_range(start, periods=len(values), freq="7D")
    return pd.Series(values, index=index, dtype=float), pd.Series(1.0, index=index)


# --------------------------------------------------------------------------
# Von Hand nachgerechnete Beispiele
# --------------------------------------------------------------------------

def test_z_score_by_hand():
    # Fenster 4 Wochen, Werte 1, 2, 3, 6:
    #   Mittel = 12 / 4 = 3
    #   Abweichungen −2, −1, 0, 3, Quadrate 4, 1, 0, 9, Summe 14
    #   Standardabweichung (n − 1) = Wurzel(14 / 3) = 2,1602
    #   z = (6 − 3) / 2,1602 = 1,3887
    s, block = weekly_series([1, 2, 3, 6])
    z = metrics.z_score(s, 4, s.index[0], block, max_missing=0)
    assert z.iloc[-1] == pytest.approx(3 / math.sqrt(14 / 3))
    assert z.iloc[-1] == pytest.approx(1.3887, abs=1e-4)
    assert z.iloc[:3].isna().all()  # Fenster noch nicht voll


def test_cot_index_by_hand():
    # Fenster 3: Werte 1, 5, 3 -> (3 − 1) / (5 − 1) × 100 = 50
    s, block = weekly_series([1, 5, 3])
    assert metrics.cot_index(s, 3, s.index[0], block, max_missing=0).iloc[-1] == pytest.approx(50)
    s, block = weekly_series([1, 5, 6])
    assert metrics.cot_index(s, 3, s.index[0], block, max_missing=0).iloc[-1] == 100
    s, block = weekly_series([4, 5, -2])
    assert metrics.cot_index(s, 3, s.index[0], block, max_missing=0).iloc[-1] == 0


def test_cot_index_always_between_0_and_100():
    rng = np.random.default_rng(1)
    values = rng.normal(size=400).cumsum() * 1e6
    values[rng.choice(400, 30, replace=False)] = np.nan
    s, block = weekly_series(values)
    # Im Schnitt vier Lücken pro Fenster: mehr erlauben als im Betrieb, damit genug Werte entstehen
    cot = metrics.cot_index(s, 52, s.index[0], block, max_missing=12)
    assert cot.notna().sum() > 200
    assert cot.dropna().between(0, 100).all()
    assert (cot == 0).any() and (cot == 100).any()


def test_flat_window_gives_no_value():
    s, block = weekly_series([7, 7, 7])
    assert metrics.cot_index(s, 3, s.index[0], block, max_missing=0).isna().all()
    assert metrics.z_score(s, 3, s.index[0], block, max_missing=0).isna().all()


# --------------------------------------------------------------------------
# Lücken, Startpunkte, Einheiten
# --------------------------------------------------------------------------

def test_missing_values_stay_missing():
    s, block = weekly_series([1, np.nan, np.nan, 4, 5, np.nan])
    cot = metrics.cot_index(s, 4, s.index[0], block, max_missing=1)
    assert cot.isna().all()  # zu viele Lücken oder aktueller Wert fehlt
    cot = metrics.cot_index(s, 4, s.index[0], block, max_missing=2)
    assert cot.iloc[4] == 100 and pd.isna(cot.iloc[5])


def test_window_never_before_segment_start():
    s, block = weekly_series(range(10))
    cot = metrics.cot_index(s, 3, s.index[4], block, max_missing=0)
    assert cot.first_valid_index() == s.index[6]  # erstes Fenster s.index[4..6]


def test_no_window_across_unit_change():
    s, _ = weekly_series(range(10))
    block = pd.Series([1.0] * 5 + [2.0] * 5, index=s.index)  # Einheit wechselt bei Woche 5
    cot = metrics.cot_index(s, 3, s.index[0], block, max_missing=0)
    assert cot.iloc[5:7].isna().all()  # Fenster würde den Wechsel überspannen
    assert cot.iloc[7] == 100
    d = metrics.change(s, 2, s.index[0], block)
    assert d.iloc[5:7].isna().all() and d.iloc[7] == 2


def test_to_grid_blocks_follow_unit_change():
    w = validate.load(fetch.WEEKLY_CSV)
    grid = metrics.to_grid(w)
    assert grid.loc["2023-04-14", "unit"] == "lots" and grid.loc["2023-04-21", "unit"] == "MWh"
    assert grid.loc["2023-04-21", "block"] != grid.loc["2023-04-14", "block"]
    assert grid.loc["2026-11-27", "block"] == grid.loc["2023-04-21", "block"]  # MWh und MWHO sind dieselbe Einheit
    assert grid.loc["2025-12-26"].isna()["ref_date"]  # fehlende Woche bleibt leer


def test_divergence():
    a = pd.Series([1.0, -2.0, 3.0, np.nan, 0.0])
    b = pd.Series([2.0, 5.0, -1.0, 4.0, 1.0])
    d = metrics.divergence(a, b)
    assert list(d.iloc[:3]) == [0.0, 1.0, 1.0]
    assert d.iloc[3:].isna().all()


# --------------------------------------------------------------------------
# Echte Daten (Analysestand)
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def m():
    return metrics.metrics_frame(validate.load(fetch.WEEKLY_CSV))


def test_real_metrics_pass_checks(m):
    assert metrics.check(m) == []


def test_real_first_values(m):
    assert m["spec_cot52"].first_valid_index() == pd.Timestamp("2026-05-22")  # 51 Wochen nach 30.05.2025
    assert m["spec_cot156"].isna().all()  # zu kurz für 3 Jahre
    assert m["spec_ifi_ifu_cot156"].first_valid_index() == pd.Timestamp("2026-04-10")  # 155 Wochen nach 21.04.2023
    assert m.loc[: "2024-04-11", "spec_ifi_ifu_cot52"].isna().all()


def test_real_open_interest(m):
    row = m.loc["2026-11-27"]
    assert row["oi"] == 341790473  # Summe Long, siehe Schritt 1
    assert row["oi_d4"] == row["oi"] - m.loc["2026-10-30", "oi"]


def test_check_catches_out_of_range(m):
    broken = m.copy()
    broken.loc["2026-11-27", "spec_cot52"] = 120
    assert any("0–100" in f for f in metrics.check(broken))
    broken = m.copy()
    broken.loc["2026-01-02", "spec_cot52"] = 50  # vor dem ersten erlaubten Termin
    assert any("Startpunkt" in f for f in metrics.check(broken))


# --------------------------------------------------------------------------
# Was die Seite bekommt
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def site():
    return metrics.site_metrics(validate.load(fetch.WEEKLY_CSV))


def test_main_series_is_sum_of_financials(site):
    main = [r for r in site["rows"] if r["main"]]
    assert [r["key"] for r in main] == ["spec"]


def test_ifi_ifu_get_note_instead_of_marking(site):
    rows = {r["key"]: r for r in site["rows"]}
    assert abs(rows["ifi"]["z52"]) >= metrics.Z_MARK  # z = −4,69 am 27.11.2026
    for key in ("ifi", "ifu"):
        assert rows[key]["z_marked"] is False
        assert "Umschichtungen" in rows[key]["note"]
    for key in ("spec", "spec_ifi_ifu", "oth", "com"):
        assert rows[key]["note"] is None


def test_only_gross_per_actor(site):
    for r in site["rows"]:
        assert "net_per_actor" not in r
    spec = next(r for r in site["rows"] if r["key"] == "spec")
    # (Long + Short) von ifi, ifu, oth am 27.11.2026 geteilt durch 57 + 238 + 8 Akteure
    gross = 30397709 + 57876197 + 29388469 + 19091499 + 873516 + 1132972
    assert spec["gross_per_actor"] == round(gross / 303)
