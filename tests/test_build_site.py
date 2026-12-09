"""Tests für build_site.py: Daten der Seite, Änderungsliste, Schutz vor kaputten Daten."""

import json
from datetime import date

import pytest

import build_site
import fetch
import validate


def site_data(site_dir):
    text = (site_dir / "data" / "site.js").read_text(encoding="utf-8")
    prefix = "window.SITE_DATA = "
    start = text.index(prefix) + len(prefix)
    return json.loads(text[start:].rstrip().rstrip(";"))


@pytest.fixture()
def built(tmp_path):
    build_site.build(fetch.WEEKLY_CSV, tmp_path, today=date(2026, 12, 8))
    return tmp_path


def test_site_data_for_latest_week(built):
    data = site_data(built)
    latest = data["latest"]
    assert latest["ref_date"] == "2026-11-27"
    ifi = next(r for r in latest["groups"] if r["group"] == "ifi")
    assert ifi["long"] == 30397709 and ifi["net"] == ifi["long"] - ifi["short"]
    assert ifi["persons"] == 57
    ope = next(r for r in latest["groups"] if r["group"] == "ope")
    assert ope["visible"] is False and ope["net"] is None  # fehlend, nicht 0
    assert latest["price_mean"] is None and latest["price_ref_day"] == 301.82
    assert "Preiswoche unvollständig" in latest["flags"]


def test_group_label_for_ifu(built):
    assert site_data(built)["groups"]["ifu"] == "Investmentfonds (inkl. Hedgefonds)"


def test_series_start_in_mwh_period(built):
    series = site_data(built)["series"]
    assert len(series["t"]) == 188  # ab 21.04.2023, ohne die Lots-Zeit
    assert series["t"][0] == 1682035200  # 21.04.2023 00:00 UTC
    assert len(series["ifi_net"]) == len(series["oth_persons"]) == len(series["t"])
    assert None in series["oth_net"]  # unterdrückte Wochen bleiben Lücken


def test_no_changes_on_first_build(built):
    assert site_data(built)["changes"] == []
    assert (built / "data" / "weekly.csv").exists()


def test_changed_week_is_logged(built, tmp_path_factory):
    weekly = validate.load(fetch.WEEKLY_CSV)
    mask = weekly["ref_date"] == "2026-08-28"
    weekly.loc[mask, ["ifu_long", "ifu_net"]] += 1000
    path = tmp_path_factory.mktemp("neu") / "weekly.csv"
    weekly.to_csv(path, index=False)

    build_site.build(path, built, today=date(2026, 12, 10))
    changes = site_data(built)["changes"]
    assert len(changes) == 1
    assert changes[0]["ref_date"] == "2026-08-28"
    assert changes[0]["detected_on"] == "2026-12-10"
    assert changes[0]["groups"] == [{"group": "ifu", "label": "Investmentfonds (inkl. Hedgefonds)"}]

    # Ein weiterer Lauf ohne neue Änderung hängt nichts an
    build_site.build(path, built, today=date(2026, 12, 17))
    assert len(site_data(built)["changes"]) == 1


def test_broken_table_leaves_site_unchanged(built, tmp_path_factory):
    before = (built / "data" / "site.js").read_bytes()
    weekly = validate.load(fetch.WEEKLY_CSV)
    weekly.loc[weekly.index[-1], "ifi_net"] += 1
    path = tmp_path_factory.mktemp("kaputt") / "weekly.csv"
    weekly.to_csv(path, index=False)
    with pytest.raises(SystemExit):
        build_site.build(path, built, today=date(2026, 12, 10))
    assert (built / "data" / "site.js").read_bytes() == before


def test_repo_url_default_and_override(built, tmp_path_factory):
    assert site_data(built)["repo_url"] == "../README.md"
    other = tmp_path_factory.mktemp("pages")
    build_site.build(fetch.WEEKLY_CSV, other, today=date(2026, 12, 8),
                     repo_url="https://github.com/beispiel/strom#readme")
    assert site_data(other)["repo_url"] == "https://github.com/beispiel/strom#readme"


def test_reading_help_box():
    """Tab "Diese Woche": aufklappbarer Kasten, zugeklappt, alle sieben Begriffe."""
    import re
    html = (build_site.SITE_DIR / "index.html").read_text(encoding="utf-8")
    woche = html.split('id="panel-woche"')[1].split('id="panel-positionen"')[0]
    box = re.search(r"<details([^>]*)>(.*?)</details>", woche, re.S)
    assert box, "Kasten fehlt im Tab Diese Woche"
    assert "open" not in box.group(1)  # standardmäßig zugeklappt
    assert "<summary>So liest du diese Seite</summary>" in box.group(2)
    terms = re.findall(r"<dt>(.*?)</dt>", box.group(2))
    assert terms == ["Long", "Short", "Netto-Position", "Finanzakteure und Commercials",
                     "COT-Index", "Z-Score", "Day-Ahead-Preis und Future-Preis"]
    assert len(re.findall(r"<dd>", box.group(2))) == 7
    # steht oben im Tab, vor der Wochentabelle
    assert woche.index("<details") < woche.index('id="woche-tabelle"')
    for banned in ("Kaufsignal", "bullish", "bearish"):
        assert banned not in box.group(2)
