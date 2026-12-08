"""Snapshot-Tests: prüfen den eingefrorenen Analysestand data/clean/weekly.csv.

Datenstand 08.12.2026, letzter Stichtag 27.11.2026. Auf diesen Stand beziehen
sich README und analysis.ipynb. Einige Erwartungen gelten nur für genau diesen
Stand (z. B. die zwei unausgeglichenen Wochen) und würden mit neueren Daten
nicht mehr stimmen; der Wochenbetrieb prüft deshalb mit validate.py.
"""

import pandas as pd
import pytest

import fetch
import validate

# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def weekly():
    if not fetch.WEEKLY_CSV.exists():
        pytest.skip("data/clean/weekly.csv fehlt - zuerst fetch.py ausführen")
    return pd.read_csv(fetch.WEEKLY_CSV, parse_dates=["ref_date", "price_window_start", "price_window_end"])


def test_real_no_duplicate_weeks_and_sorted(weekly):
    assert weekly["ref_date"].is_unique
    assert weekly["ref_date"].is_monotonic_increasing
    iso = weekly["ref_date"].dt.isocalendar()
    assert not iso[["year", "week"]].duplicated().any()


def test_real_net_equals_long_minus_short(weekly):
    for group in fetch.GROUPS:
        visible = weekly[weekly[f"{group}_long"].notna()]
        assert (visible[f"{group}_net"] == visible[f"{group}_long"] - visible[f"{group}_short"]).all()
        # Unterdrückte Gruppen sind in allen vier Spalten leer
        hidden = weekly[weekly[f"{group}_long"].isna()]
        assert hidden[[f"{group}_short", f"{group}_net", f"{group}_persons"]].isna().all().all()


def test_real_units_match_regimes(weekly):
    assert (weekly.loc[weekly["regime"] != "lots", "unit"] == "MWh").all()
    assert set(weekly.loc[weekly["regime"] == "lots", "unit"]) <= {"lots", "unknown"}
    assert (weekly.loc[weekly["regime"] == "mwh_main", "ref_date"] >= "2025-05-30").all()


def test_real_visible_groups_have_at_least_five_persons(weekly):
    for group in fetch.GROUPS:
        assert weekly[f"{group}_persons"].dropna().min() >= 5


def test_real_main_window_is_clean(weekly):
    main = weekly[weekly["regime"] == "mwh_main"]
    assert not main["flag_oth_masked"].any()
    assert main["spec_net"].notna().all()
    unbalanced = set(main.loc[main["flag_unbalanced"], "ref_date"].dt.strftime("%Y-%m-%d"))
    assert unbalanced == {"2026-04-30", "2026-06-05"}
    # In ausgeglichenen Wochen gilt: Spekulanten netto = -Commercials netto
    balanced = main[~main["flag_unbalanced"]]
    assert ((balanced["spec_net"] + balanced["com_net"]).abs() <= fetch.BALANCE_TOLERANCE).all()


def test_real_robust_window_has_ifi_ifu_every_week(weekly):
    robust = weekly[weekly["regime"] != "lots"]
    assert robust["spec_net_ifi_ifu"].notna().all()


def test_real_price_window_ends_on_reference_date(weekly):
    assert (weekly["price_window_end"] == weekly["ref_date"]).all()
    assert ((weekly["ref_date"] - weekly["price_window_start"]).dt.days == 6).all()
    friday = weekly[~weekly["flag_ref_not_friday"]]
    assert (friday["price_window_start"].dt.day_name() == "Saturday").all()
    thursday = weekly[weekly["flag_ref_not_friday"]]
    assert (thursday["ref_date"].dt.day_name() == "Thursday").all()
    assert (thursday["price_window_start"].dt.day_name() == "Friday").all()


def test_real_incomplete_price_weeks_are_empty(weekly):
    incomplete = weekly["price_n_days"] < 7
    assert (weekly["flag_price_incomplete"] == incomplete).all()
    assert weekly.loc[incomplete, "price_mean"].isna().all()
    assert weekly.loc[~incomplete, "price_mean"].notna().all()
    # Der 21.11.2026 fehlt bei SMARD; er liegt im Fenster des Stichtags 27.11.2026
    row = weekly[weekly["ref_date"] == "2026-11-27"].iloc[0]
    assert row["price_n_days"] == 6 and pd.isna(row["price_mean"])


def test_snapshot_stand(weekly):
    assert len(weekly) == 294
    assert weekly["ref_date"].min() == pd.Timestamp("2021-03-26")
    assert weekly["ref_date"].max() == pd.Timestamp("2026-11-27")
    assert (weekly["regime"] == "mwh_main").sum() == 78


def test_snapshot_passes_validation():
    report = validate.check(validate.load(fetch.WEEKLY_CSV), today=pd.Timestamp("2026-12-08").date())
    assert report["status"] == "ok", report["failures"]
