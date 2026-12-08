"""Tests für das Parsing in fetch.py.

Der erste Teil arbeitet mit kleinen, von Hand gebauten Datensätzen und braucht
kein Netz. Der zweite Teil prüft die echte data/clean/weekly.csv und wird
übersprungen, solange fetch.py noch nicht gelaufen ist.
"""

import math
from datetime import date

import pandas as pd
import pytest

import fetch

BERLIN_MIDNIGHT_MS = {
    # Mitternacht deutscher Zeit als UTC-Millisekunden
    date(2026, 11, 16): 1794783600000,  # Sonntag 23:00 UTC = Montag 00:00 MEZ
}


def make_doc(ref="2026-11-27", unit="MWHO", rptype="COMB", status="NEWT", groups=None, doc_id="1"):
    """Baut einen Register-Datensatz im echten Format.

    groups: {"ifi": (long, short, personen)}; nicht genannte Gruppen sind
    unterdrückt (Personenzahl ".", Positionen 0), so wie es das Register zeigt.
    """
    groups = groups or {}
    doc = {
        "id": doc_id,
        "entity_type": "weekly_pos",
        "tv_mic": "XEER",
        "wp_vpcode": "DEBM",
        "wp_refdt": f"{ref}T00:00:00Z",
        "wp_pubdt": "2026-12-01T07:00:04Z",
        "wp_sts": status,
        "wp_munit": unit,
        "wp_rptype": rptype,
        "wp_pos_name": list(fetch.EXPECTED_POS_NAME),
        "wp_pos_cat": list(fetch.EXPECTED_POS_CAT),
    }
    for group in fetch.GROUPS:
        if group in groups:
            long_total, short_total, persons = groups[group]
            # RISKR, OTHER, TOTAL, drei Veränderungen, drei Prozentwerte, Personen
            doc[f"wp_{group}_lo"] = ["0", str(long_total), str(long_total), "5", "5", "5", "0", "1", "1", str(persons)]
            doc[f"wp_{group}_sh"] = ["0", str(short_total), str(short_total), "7", "7", "7", "0", "1", "1"]
        else:
            doc[f"wp_{group}_lo"] = ["0"] * 9 + ["."]
            doc[f"wp_{group}_sh"] = ["0"] * 9
    return doc


BALANCED = {"ifi": (100, 300, 50), "ifu": (200, 100, 200), "oth": (10, 20, 6), "com": (1000, 890, 220)}


# --------------------------------------------------------------------------
# ESMA-Parsing
# --------------------------------------------------------------------------

def test_net_is_long_minus_short():
    df = fetch.parse_esma([make_doc(groups=BALANCED)])
    row = df.iloc[0]
    for group in ("ifi", "ifu", "oth", "com"):
        assert row[f"{group}_net"] == row[f"{group}_long"] - row[f"{group}_short"]
    assert row["ifi_net"] == -200
    assert row["com_persons"] == 220


def test_takes_total_and_ignores_change_block():
    # Die Veränderungswerte (5 bzw. 7) dürfen nirgends in der Tabelle landen.
    df = fetch.parse_esma([make_doc(groups={"ifi": (100, 300, 50)})])
    assert df.loc[0, "ifi_long"] == 100
    assert df.loc[0, "ifi_short"] == 300


def test_masked_group_is_missing_not_zero():
    groups = {k: v for k, v in BALANCED.items() if k != "oth"}
    df = fetch.parse_esma([make_doc(groups=groups)])
    row = df.iloc[0]
    assert pd.isna(row["oth_long"]) and pd.isna(row["oth_short"]) and pd.isna(row["oth_net"])
    assert row["masked_groups"] == "oth,ope"
    assert row["flag_oth_masked"]
    # Ohne oth gibt es keine Spekulanten-Summe, aber die Variante ifi + ifu
    assert pd.isna(row["spec_net"])
    assert row["spec_net_ifi_ifu"] == -200 + 100


def test_speculators_are_ifi_ifu_oth():
    df = fetch.parse_esma([make_doc(groups=BALANCED)])
    assert df.loc[0, "spec_net"] == -200 + 100 - 10
    # Die Netto-Positionen aller Gruppen heben sich auf: Spekulanten = -Commercials
    assert df.loc[0, "spec_net"] == -df.loc[0, "com_net"]


@pytest.mark.parametrize("raw, expected", [("MWh", "MWh"), ("MWHO", "MWh"), ("LOTS", "lots"), ("OTHER", "unknown")])
def test_units(raw, expected):
    df = fetch.parse_esma([make_doc(unit=raw, groups=BALANCED)])
    assert df.loc[0, "unit_raw"] == raw
    assert df.loc[0, "unit"] == expected


def test_only_comb_is_kept_and_weeks_are_unique():
    docs = [
        make_doc(ref="2026-11-20", groups=BALANCED, doc_id="1"),
        make_doc(ref="2026-11-27", groups=BALANCED, doc_id="2"),
        make_doc(ref="2026-11-27", rptype="FUTR", groups=BALANCED, doc_id="3"),
    ]
    df = fetch.parse_esma(docs)
    assert len(df) == 2
    assert df["ref_date"].is_unique
    assert list(df["ref_date"]) == [date(2026, 11, 20), date(2026, 11, 27)]


def test_duplicate_week_raises():
    docs = [make_doc(groups=BALANCED, doc_id="1"), make_doc(groups=BALANCED, doc_id="2")]
    with pytest.raises(ValueError, match="Mehrere Datensätze"):
        fetch.parse_esma(docs)


def test_changed_array_layout_raises():
    doc = make_doc(groups=BALANCED)
    doc["wp_pos_cat"] = ["TOTAL", "RISKR", "OTHER"] * 3
    with pytest.raises(ValueError, match="Array-Aufbau"):
        fetch.parse_esma([doc])


def test_unbalanced_flag():
    balanced = fetch.parse_esma([make_doc(groups=BALANCED)])
    assert balanced.loc[0, "imbalance"] == 0
    assert not balanced.loc[0, "flag_unbalanced"]

    groups = dict(BALANCED, com=(1000, 500, 220))
    unbalanced = fetch.parse_esma([make_doc(groups=groups)])
    assert unbalanced.loc[0, "imbalance"] == 390
    assert unbalanced.loc[0, "flag_unbalanced"]


def test_regime_and_calendar_flags():
    docs = [
        make_doc(ref="2023-04-14", unit="LOTS", groups=BALANCED, doc_id="1"),
        make_doc(ref="2023-04-21", unit="MWh", groups=BALANCED, doc_id="2"),
        make_doc(ref="2025-05-30", unit="MWh", groups=BALANCED, doc_id="3"),
        make_doc(ref="2026-04-02", groups=BALANCED, doc_id="4"),  # Gründonnerstag
    ]
    df = fetch.parse_esma(docs)
    assert list(df["regime"]) == ["lots", "mwh_early", "mwh_main", "mwh_main"]
    assert list(df["flag_ref_not_friday"]) == [False, False, False, True]
    assert pd.isna(df.loc[0, "days_since_prev"])
    assert df.loc[1, "days_since_prev"] == 7
    assert list(df["flag_gap_before"]) == [False, False, True, True]


# --------------------------------------------------------------------------
# SMARD: Zeitzonen und Preisfenster
# --------------------------------------------------------------------------

def test_smard_timestamp_is_read_in_german_time():
    ms = BERLIN_MIDNIGHT_MS[date(2026, 11, 16)]
    # In UTC wäre das noch Sonntag, der 15.11. - also die Vorwoche.
    assert pd.Timestamp(ms, unit="ms", tz="UTC").date() == date(2026, 11, 15)
    assert fetch.smard_ms_to_berlin_date(ms) == date(2026, 11, 16)


def test_smard_timestamp_not_at_midnight_raises():
    with pytest.raises(ValueError):
        fetch.smard_ms_to_berlin_date(BERLIN_MIDNIGHT_MS[date(2026, 11, 16)] + 3600_000)


def test_hours_in_local_day_follow_dst():
    assert fetch.hours_in_local_day(date(2026, 3, 28)) == 24
    assert fetch.hours_in_local_day(date(2026, 3, 29)) == 23  # Sommerzeit beginnt
    assert fetch.hours_in_local_day(date(2026, 10, 25)) == 25  # Sommerzeit endet


def test_parse_smard_days_keeps_nulls_missing():
    ms = BERLIN_MIDNIGHT_MS[date(2026, 11, 16)]
    day = 24 * 3600_000
    series = fetch.parse_smard_days([{"series": [[ms, 100.0], [ms + day, None], [ms + 2 * day, 0.0]]}])
    assert series[date(2026, 11, 16)] == 100.0
    assert math.isnan(series[date(2026, 11, 17)])
    assert series[date(2026, 11, 18)] == 0.0  # 0 ist ein gültiger Preis, keine Lücke


def daily_series(start, values):
    return pd.Series({start + pd.Timedelta(days=i).to_pytimedelta(): v for i, v in enumerate(values)})


def test_price_window_ends_on_friday_reference_date():
    # Fr 13.11. bis Sa 28.11.2026; nur Sa 21.11. bis Fr 27.11. dürfen zählen
    values = [999.0] * 8 + [10, 20, 30, 40, 50, 60, 70] + [999.0]
    daily = daily_series(date(2026, 11, 13), values)
    window = fetch.price_window(date(2026, 11, 27), daily)
    assert window["price_window_start"] == date(2026, 11, 21)  # Samstag
    assert window["price_window_end"] == date(2026, 11, 27)    # Stichtag selbst
    assert window["price_n_days"] == 7
    assert window["price_mean"] == pytest.approx(40.0)
    assert window["price_ref_day"] == 70


def test_price_window_for_thursday_reference_date():
    daily = daily_series(date(2026, 3, 20), [50.0] * 20)
    window = fetch.price_window(date(2026, 4, 2), daily)  # Gründonnerstag
    assert window["price_window_start"] == date(2026, 3, 27)  # Freitag
    assert window["price_window_start"].strftime("%a") == "Fri"
    assert window["price_window_end"] == date(2026, 4, 2)


def test_price_mean_is_weighted_by_hours():
    # Fenster Sa 24.10. bis Fr 30.10.2026 enthält den 25-Stunden-Sonntag
    values = [100.0, 0.0, 100.0, 100.0, 100.0, 100.0, 100.0]
    daily = daily_series(date(2026, 10, 24), values)
    window = fetch.price_window(date(2026, 10, 30), daily)
    hours = 6 * 24 + 25
    assert window["price_mean"] == pytest.approx(100.0 * 6 * 24 / hours)
    assert window["price_mean"] != pytest.approx(sum(values) / 7)


def test_missing_day_leaves_week_empty():
    values = [10.0, float("nan"), 30.0, 40.0, 50.0, 60.0, 70.0]
    daily = daily_series(date(2026, 11, 21), values)
    window = fetch.price_window(date(2026, 11, 27), daily)
    assert window["price_n_days"] == 6
    assert math.isnan(window["price_mean"])
    assert window["price_ref_day"] == 70.0


def test_select_smard_chunks():
    stamps = [1735686000000, 1767222000000]  # 01.01.2025 und 01.01.2026, deutsche Zeit
    assert fetch.select_smard_chunks(stamps, date(2025, 12, 27), date(2026, 1, 2)) == stamps
    assert fetch.select_smard_chunks(stamps, date(2026, 2, 1), date(2026, 3, 1)) == [1767222000000]
    assert fetch.select_smard_chunks(stamps, date(2025, 2, 1), date(2025, 3, 1)) == [1735686000000]


# --------------------------------------------------------------------------
# Die echte Tabelle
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
