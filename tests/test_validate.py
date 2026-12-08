"""Tests für validate.py: Was stoppt die Veröffentlichung, was wird nur gemeldet?

Grundlage ist der eingefrorene Analysestand; jeder Test baut daraus eine
gezielt veränderte Kopie.
"""

from datetime import date

import numpy as np
import pandas as pd
import pytest

import fetch
import validate

TODAY = date(2026, 12, 8)


@pytest.fixture()
def weekly():
    return validate.load(fetch.WEEKLY_CSV)


def test_clean_table_is_ok(weekly):
    report = validate.check(weekly, previous=weekly.copy(), today=TODAY)
    assert report["status"] == "ok"
    assert report["failures"] == []
    assert report["summary"]["latest_ref_date"] == "2026-11-27"
    assert report["summary"]["new_weeks"] == []


def test_new_week_is_reported(weekly):
    previous = weekly.iloc[:-1]
    report = validate.check(weekly, previous=previous, today=TODAY)
    assert report["status"] == "ok"
    assert report["summary"]["new_weeks"] == ["2026-11-27"]
    # Die neue Woche hat eine unvollständige Preiswoche (21.11. fehlt): Hinweis, kein Fehler
    assert any("2026-11-27" in w and "Preiswoche unvollständig" in w for w in report["warnings"])


def test_lost_weeks_stop_publication(weekly):
    report = validate.check(weekly.iloc[:-3], previous=weekly, today=TODAY)
    assert report["status"] == "fail"
    assert any("fehlen" in f for f in report["failures"])


def test_unknown_unit_stops_publication(weekly):
    weekly.loc[weekly.index[-1], ["unit_raw", "unit"]] = ["TONS", "unknown"]
    report = validate.check(weekly, today=TODAY)
    assert report["status"] == "fail"
    assert any("unbekannte Einheit" in f for f in report["failures"])


def test_wrong_net_stops_publication(weekly):
    weekly.loc[weekly.index[-1], "ifi_net"] += 1
    assert validate.check(weekly, today=TODAY)["status"] == "fail"


def test_too_few_persons_stops_publication(weekly):
    weekly.loc[weekly.index[-1], "oth_persons"] = 3
    report = validate.check(weekly, today=TODAY)
    assert report["status"] == "fail"
    assert any("weniger als 5" in f for f in report["failures"])


def test_half_masked_group_stops_publication(weekly):
    row = weekly.index[-1]
    weekly.loc[row, "ope_short"] = 100.0  # ope ist unterdrückt, short müsste leer sein
    assert validate.check(weekly, today=TODAY)["status"] == "fail"


def test_price_mean_with_missing_day_stops_publication(weekly):
    weekly.loc[weekly.index[-1], "price_mean"] = 250.0  # 27.11. hat nur 6 Preistage
    assert validate.check(weekly, today=TODAY)["status"] == "fail"


def test_duplicate_week_stops_publication(weekly):
    doubled = pd.concat([weekly, weekly.iloc[[-1]]], ignore_index=True)
    assert validate.check(doubled, today=TODAY)["status"] == "fail"


def test_missing_column_stops_publication(weekly):
    assert validate.check(weekly.drop(columns="spec_net"), today=TODAY)["status"] == "fail"


def test_stale_data_is_only_a_warning(weekly):
    report = validate.check(weekly, today=date(2027, 1, 20))
    assert report["status"] == "ok"
    assert any("Tage alt" in w for w in report["warnings"])


def test_changed_history_is_only_a_warning(weekly):
    previous = weekly.copy()
    # Eine Nachmeldung ändert Long, und damit auch Netto
    weekly.loc[weekly["ref_date"] == "2026-08-28", ["ifi_long", "ifi_net"]] += 5
    report = validate.check(weekly, previous=previous, today=TODAY)
    assert report["status"] == "ok"
    assert report["summary"]["changed_weeks"] == ["2026-08-28"]


def test_both_missing_values_count_as_unchanged(weekly):
    previous = weekly.copy()
    assert weekly["oth_long"].isna().any()
    report = validate.check(weekly, previous=previous, today=TODAY)
    assert report["summary"]["changed_weeks"] == []


def test_cli_exit_code(tmp_path, weekly, monkeypatch):
    bad = weekly.copy()
    bad.loc[bad.index[-1], "ifi_net"] += 1
    bad_path = tmp_path / "bad.csv"
    bad.to_csv(bad_path, index=False)
    monkeypatch.setattr("sys.argv", ["validate.py", str(bad_path), "--report", str(tmp_path / "r.json")])
    with pytest.raises(SystemExit) as exit_info:
        validate.main()
    assert exit_info.value.code == 1
    assert (tmp_path / "r.json").exists()


def test_metric_problem_stops_publication(weekly, monkeypatch):
    monkeypatch.setattr("metrics.check", lambda m: ["COT-Index außerhalb 0–100"])
    report = validate.check(weekly, today=TODAY)
    assert report["status"] == "fail"
    assert any(f.startswith("Kennzahlen:") for f in report["failures"])


def test_metric_crash_stops_publication(weekly, monkeypatch):
    def broken(_):
        raise ValueError("zwei Stichtage in derselben Woche")
    monkeypatch.setattr("metrics.metrics_frame", broken)
    report = validate.check(weekly, today=TODAY)
    assert report["status"] == "fail"
    assert any("nicht berechenbar" in f for f in report["failures"])
