# Plan Version 1.2: Tab „Strommarkt“ (nur geplant, nicht gebaut)

Stand: 09.12.2026. Nichts davon ist umgesetzt. Gebaut wird erst nach Freigabe, Haltepunkte siehe unten.

## Ziel

Ein fünfter Tab „Strommarkt“ zeigt den Day-Ahead-Preis und die Stromerzeugung nach Energieträger der letzten Tage, täglich aktualisiert. Wie der Rest der Seite beschreibt er nur: keine Prognose, kein Zusammenhang zu den Positionen behauptet, keine Handelsempfehlung.

## Daten (SMARD, Bundesnetzagentur)

Am 09.12.2026 einmal lesend geprüft: Alle Kennungen unten liefern unter `https://www.smard.de/app/chart_data/<filter>/<region>/index_hour.json` eine Indexdatei. Die Indexdateien enthalten keine Namen. **Die Namen stammen aus meinem Wissen und müssen beim Bau mit dem SMARD-Downloadcenter abgeglichen werden.**

| Filter | Region | Name (abgleichen) | Hinweis aus der Prüfung |
|---|---|---|---|
| 4169 | DE-LU | Day-Ahead-Preis | Auflösungen `hour` und `quarterhour` vorhanden; Werte bis 10.12.2026 (der Folgetag ist schon da) |
| 1223 | DE | Braunkohle | |
| 1224 | DE | Kernenergie | letzter Block Januar 2024 → nicht mehr anzeigen |
| 1225 | DE | Wind Offshore | |
| 4067 | DE | Wind Onshore | |
| 4068 | DE | Photovoltaik | Werte bis Ende 08.12.2026, also etwa ein Tag Verzug |
| 4066 | DE | Biomasse | |
| 1226 | DE | Wasserkraft | |
| 4070 | DE | Pumpspeicher | |
| 4069 | DE | Steinkohle | |
| 4071 | DE | Erdgas | |
| 1227 | DE | Sonstige Konventionelle | |
| 1228 | DE | Sonstige Erneuerbare | |
| 410 | DE | Netzlast (optional) | |

Offen beim Bau:
- Seit wann `quarterhour` beim Preis echte Viertelstundenwerte enthält. Der Index reicht genauso weit zurück wie `hour`; ob ältere Viertelstunden nur wiederholte Stundenwerte sind, habe ich nicht geprüft.
- Ob Erzeugung und Preis dieselbe Zeitkonvention haben (Beginn des Intervalls, Berliner Ortszeit, wie in `fetch.py` für den Tagespreis belegt).

**Lizenz:** CC BY 4.0, Namensnennung „Bundesnetzagentur | SMARD.de“. Für Großhandelspreise prüft die Bundesnetzagentur die Lizenzierung im Verfahren HEDWIG. Das gilt für den Preis im Tab genauso wie für die Wochenseite und muss vor der Veröffentlichung geklärt sein.

## Inhalt des Tabs (Vorschlag)

1. **Kopfzeile:** Datenstand (letzter Preis-Tag, letzte Erzeugungsstunde), Hinweis „Erzeugung etwa einen Tag Verzug“.
2. **Day-Ahead-Preis der letzten 7 Tage plus Folgetag:** Liniendiagramm in Stundenauflösung, Tooltip mit Uhrzeit und Preis. Negative Preise bleiben sichtbar, die Nulllinie ist hervorgehoben.
3. **Erzeugung nach Energieträger, letzte 7 Tage:** gestapelte Flächen in Stundenauflösung (Anteile am Ganzen, deshalb gestapelt). Höchstens 8 Farben, daher zusammengefasst:
   - Wind (Onshore und Offshore)
   - Photovoltaik
   - Biomasse
   - Wasser (Wasserkraft und Pumpspeicher)
   - Braunkohle
   - Steinkohle
   - Erdgas
   - Sonstige (konventionell und erneuerbar)

   Mit Legende und Tabellenansicht; die Palette wird wie bei Version 1 mit dem Validator geprüft.
4. **Tabelle „gestern“:** Erzeugung je Energieträger in GWh und Anteil in %, Preis als Tagesmittel, Minimum und Maximum.
5. **Bewusst nicht enthalten:** Prognosen, Vergleich mit den Positionen, Zeiträume über ein Jahr. Die Wochenseite bleibt die Hauptsache.

## Technik

- **`fetch_market.py`** (neu) übernimmt aus `fetch.py`:
  - `fetch_cached` mit Pausen zwischen den Abfragen;
  - den neutralen User-Agent;
  - die Zeitumrechnung.

  Es lädt je Reihe die Indexdatei und den letzten Wochenblock, bei Bedarf auch den vorletzten (Wochenwechsel). Das sind etwa 2 × 13 + 2 = 28 Abfragen pro Tag.
- **`validate_market.py`** (neu) stoppt die Veröffentlichung bei:
  - doppelten oder nicht aufsteigenden Zeitstempeln;
  - Tagen mit anderer Stundenzahl als 23, 24 oder 25;
  - negativer Erzeugung;
  - Preisen außerhalb der Börsengrenzen. Die genauen Grenzen beim Bau nachlesen, nicht aus dem Gedächtnis übernehmen.

  Nur als Hinweis gibt es: neuester Preis-Tag älter als morgen, Erzeugung älter als zwei Tage, fehlende Stunden. Lücken bleiben Lücken, nichts wird aufgefüllt (wie beim fehlenden 21.11.2026).
- **`build_market.py`** (neu) schreibt `site/data/market.js` (`window.MARKET_DATA`), getrennt von `site/data/site.js`. Größe etwa 8 Tage × 24 h × 9 Reihen, also unter 50 KB.
- **Tests** wie bisher:
  - Zeitumstellung (23 h und 25 h);
  - Zusammenfassen der Energieträger (Summe bleibt gleich);
  - Prüfregeln mit absichtlich kaputten Kopien;
  - Wochenwechsel beim Laden der Blöcke.

## Tägliche Action (`.github/workflows/daily.yml`)

- **Zeitplan:** täglich, zum Beispiel 15:00 UTC; die genaue Uhrzeit wird nach einigen Tagen Messung festgelegt. Die Day-Ahead-Ergebnisse erscheinen gegen Mittag, SMARD übernimmt sie mit Verzug. Zusätzlich lässt sich die Action von Hand starten.
- **Ablauf:**
  1. Pakete installieren.
  2. Tests laufen lassen.
  3. `fetch_market.py`, `validate_market.py` und `build_market.py` ausführen.
  4. Den ganzen Ordner `site/` auf Pages veröffentlichen.
- **Ohne Commits:** Die Marktdaten brauchen keinen Vergleich mit dem Vortag; die tägliche Action schreibt deshalb nichts ins Repository. Das vermeidet 365 Daten-Commits im Jahr.
- **Zusammenspiel mit der Wochen-Action:** Beide veröffentlichen immer die ganze Seite.
  - Die Wochen-Action führt deshalb zusätzlich `build_market.py` aus, damit der Strommarkt-Tab nach dem Wochenlauf nicht leer ist.
  - Die tägliche Action nimmt die Wochendaten aus dem Repository.
  - Beide Workflows teilen eine `concurrency`-Gruppe, damit nie zwei Veröffentlichungen gleichzeitig laufen.
- **Bei einem Fehler:** Die alte Seite bleibt stehen, GitHub meldet den fehlgeschlagenen Lauf per E-Mail. Bei täglichen Läufen kann das häufiger vorkommen, etwa wenn SMARD kurz nicht erreichbar ist. Zu entscheiden: einmal nach 30 Minuten wiederholen oder die Mail in Kauf nehmen.

## Schritte und Haltepunkte

| # | Schritt | Haltepunkt |
|---|---|---|
| 0 | Lizenzfrage SMARD (HEDWIG) klären, Filternamen mit dem Downloadcenter abgleichen | du entscheidest, ob gebaut wird |
| 1 | `fetch_market.py` und `validate_market.py` mit Tests; Trockenlauf lokal | Testausgabe und Prüfbericht |
| 2 | `build_market.py` und Tab „Strommarkt“; Screenshots Desktop und 375 px | du schaust dir die Seite lokal an |
| 3 | `daily.yml` schreiben, Wochen-Action ergänzen, gemeinsame `concurrency`-Gruppe | Push-Freigabe |
| 4 | einige Tage laufen lassen, Uhrzeit anpassen | zwei Wochen ohne unerklärte Fehler |

Geschätzter Aufwand: 2–3 Sitzungen.

## Offene Fragen zu 1.2

1. Soll die Netzlast (410) dazu, etwa als Linie über der gestapelten Erzeugung? Sie würde zeigen, wie viel importiert oder exportiert wird; sie ist aber eine Größe mehr zum Erklären.
2. Preis in Stunden- oder Viertelstundenauflösung? Mein Vorschlag: Stunden, weil sie lesbarer sind und zur Erzeugung passen.
3. Reicht ein Zeitraum von 7 Tagen, oder soll es zusätzlich einen Monats- oder Jahresverlauf als Tageswerte geben?
4. Tägliche Fehler-Mails in Kauf nehmen oder einen automatischen zweiten Versuch einbauen?
