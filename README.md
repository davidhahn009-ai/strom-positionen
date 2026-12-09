# Führen oder folgen Spekulanten-Positionen dem Strompreis?

Ein Lernprojekt zu Datenpipelines, Zeitreihen und ehrlicher Statistik. **Kein Produkt und keine Handelsempfehlung.**

**Frage:** Laufen die Positionen der Finanzakteure im EEX German Power Base Future dem Strompreis voraus oder hinterher?

## Ergebnis

Im Hauptfenster (30.05.2025 bis 27.11.2026, 75 Wochenpaare) ist **weder ein Vorlauf noch ein Nachlauf nachweisbar**: Für Lags von −4 bis +4 Wochen bleibt der größte Ausschlag bei r = +0,20 (korrigierter p-Wert 0,44). Dieser Ausschlag bei Lag +1 sieht aus wie „Positionen führen“, ist aber ein Artefakt der Zeitzuordnung. Im längeren Fenster ab 21.04.2023 zeigt sich ein schwacher Gleichlauf in derselben Woche (Lag 0); das ist eine **Hypothese aus einem Nebentest, kein Befund**. Die Stichprobe ist zu klein, um schwache Zusammenhänge auszuschließen: „Nichts nachweisbar“ heißt nicht „es gibt nichts“.

![Kreuzkorrelation im Hauptfenster](figures/kreuzkorrelation.png)

Lesart: Ein **positiver Lag** bedeutet, dass die Positionsänderung vor der Preisänderung liegt (Positionen führen), ein negativer, dass der Preis führt.

### Der Lag-+1-Effekt ist ein Artefakt der Zeitzuordnung

Die Veränderung eines Wochen*mittels* enthält auch Preisbewegungen der Vorwoche. Ersetzt man das Mittel durch den Tagespreis am Stichtag, wandert der Ausschlag von Lag +1 nach Lag 0:

| Preisvariable | Fenster | r bei Lag 0 | r bei Lag +1 |
|---|---|---|---|
| Wochenmittel | Hauptfenster | +0,01 | **+0,20** (p = 0,44) |
| Tagespreis am Stichtag | Hauptfenster | **+0,21** | −0,07 |
| Wochenmittel | ab 21.04.2023 | +0,12 | **+0,20** (p = 0,036) |
| Tagespreis am Stichtag | ab 21.04.2023 | **+0,20** | −0,02 |

p-Werte sind für neun getestete Lags korrigiert (Block-Permutation).

Im langen Fenster hätte das Wochenmittel also einen „signifikanten Vorlauf“ geliefert. Eine Simulation im Notebook zeigt denselben Mechanismus: Reagieren erfundene Positionen *ausschließlich* auf den Preis derselben Woche, ergibt das Wochenmittel trotzdem r = 0,42 bei Lag +1, der Preis am letzten Wochentag dagegen 0,00.

### Gleichlauf bei Lag 0: Hypothese, nicht Befund

Im Fenster ab 21.04.2023 (`ifi` + `ifu`, 186 Wochenpaare, Tagespreis am Stichtag) ist r = +0,20 bei Lag 0 auch nach Korrektur auffällig (p = 0,010 mit Block-Permutation, 0,035 mit zirkulärer Verschiebung). Warum das trotzdem kein Befund ist:

- Es stammt aus einer Robustheitsvariante, nicht aus dem vorab festgelegten Haupttest. Im Hauptfenster ist selbst der ähnlich große Wert (+0,21) nicht auffällig (p = 0,31).
- Es ist schwach (rund 4 % der Schwankung). Ohne die fünf einflussreichsten Wochen sinkt r auf 0,13 und ist nicht mehr auffällig (p = 0,34).
- Es wurden viele Varianten gerechnet; die Korrektur deckt nur die neun Lags ab, nicht die Zahl der Varianten.
- Gleichzeitigkeit sagt nichts darüber, wer wen bewegt.

Prüfen ließe sich die Hypothese nur mit **neuen** Wochen und einem vorher festgelegten Test.

## Daten

Abgerufen am 08.12.2026, letzter Stichtag 27.11.2026.

| Quelle | Was | Links |
|---|---|---|
| ESMA, Weekly Position Reporting nach MiFID II Art. 58 | Wochenpositionen je Meldegruppe, Produkt `DEBM`, Handelsplatz `XEER`, Berichtstyp `COMB` (Futures und Optionen) | [Register](https://registers.esma.europa.eu/publication/searchRegister?core=esma_registers_coder58), [Solr-Abfrage](https://registers.esma.europa.eu/solr/esma_registers_coder58/select?q=wp_vpcode:DEBM&wt=json), [Nutzungsbedingungen des Registers](https://registers.esma.europa.eu/publication/legalNoticePage) |
| SMARD (Bundesnetzagentur) | Day-Ahead-Preis DE/LU in EUR/MWh (Filter 4169), Tageswerte | [smard.de](https://www.smard.de), [Datennutzung](https://www.smard.de/home/datennutzung), [Community-Dokumentation der API](https://smard.api.bund.dev) |

**Quellenangaben**

- Positionsdaten: **Quelle: ESMA, Register der wöchentlichen Positionsberichte (Art. 58 MiFID II).** Die Registerinformationen wurden hier umgerechnet und weiterverarbeitet: gefiltert auf ein Produkt, Netto-Positionen, Summen und Wochenveränderungen berechnet, unterdrückte Gruppen als fehlend behandelt. Die Originaldaten sind kostenlos im ESMA-Register abrufbar. Dieses Projekt steht in keiner Verbindung zu ESMA und wird von ESMA nicht unterstützt.
- Preisdaten: **Bundesnetzagentur | SMARD.de**, Lizenz [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.de). Die Tageswerte wurden hier zu Wochenmitteln verrechnet. Hinweis der Bundesnetzagentur: Die Lizenzierung der Großhandelspreise wird derzeit im Festlegungsverfahren HEDWIG rechtlich überprüft (Stand 10.12.2026, siehe [Datennutzung](https://www.smard.de/home/datennutzung)).

**Lizenz**

- **Code** (Python, HTML, CSS, JavaScript dieses Projekts): MIT-Lizenz, siehe [LICENSE](LICENSE).
- **Daten** (`data/clean/weekly.csv`, `site/data/` und die daraus erzeugten Grafiken): Die MIT-Lizenz gilt dafür nicht. Es gelten die Bedingungen der Quellen: für die Positionsdaten die [Nutzungsbedingungen des ESMA-Registers](https://registers.esma.europa.eu/publication/legalNoticePage), für die Preisdaten CC BY 4.0 mit der Namensnennung „Bundesnetzagentur | SMARD.de“.
- **uPlot** in `site/vendor/uplot-1.6.32/`: MIT-Lizenz von Leon Sorokin, siehe die dortige `LICENSE`.

Nicht-kommerzielles Lernprojekt, keine Handelsempfehlung.

## Methode

- **Spekulanten** = Netto-Position (Long − Short) von `ifi` (Wertpapierfirmen und Banken) + `ifu` (Investmentfonds) + `oth` (sonstige Finanzinstitute). Das ist eine Meldegruppen-Einteilung, keine Aussage über die Absicht. Wenn nichts unterdrückt ist, entspricht der Wert dem Negativen der kommerziellen Unternehmen.
- **Preiswoche:** sieben Liefertage, die **am Stichtag enden** (Samstag bis Freitag, bei Donnerstag-Stichtagen Freitag bis Donnerstag), deutsche Zeit, nach Stunden gewichtet. Fehlt ein Tag, bleibt die Woche leer.
- **Veränderungen statt Niveaus**, selbst aus den Niveaus berechnet. Träge Niveaus erzeugen Scheinkorrelationen.
- **Signifikanz:** Block-Permutation (4 Wochen), zirkuläre Verschiebung als Gegenprobe, Maximum-Statistik über alle neun Lags gegen Mehrfachtests.
- **Robustheit:** ohne die drei dominanten Wochen (05.12.2025, 16.01.2026, 06.03.2026), mit Spearman-Korrelation, im Fenster ab 21.04.2023.

**Datenregime** (Spalte `regime` in `data/clean/weekly.csv`):

| `regime` | Stichtage | Wochen | Bedeutung |
|---|---|---|---|
| `lots` | 26.03.2021 – 14.04.2023 | 106 | Meldung in Lots, nicht in MWh umrechenbar; nicht ausgewertet |
| `mwh_early` | 21.04.2023 – 23.05.2025 | 110 | MWh, `oth` oft unterdrückt; nur im Robustheitsfenster |
| `mwh_main` | ab 30.05.2025 | 78 | MWh, alle vier genutzten Gruppen sichtbar; Hauptfenster |

![Netto-Positionen und Wochenpreis](figures/ueberblick.png)

## Einschränkungen

1. **Day-Ahead statt Future-Preis.** Die Positionen beziehen sich auf Futures und Optionen mit Laufzeiten von Tagen bis Jahren, der Preis hier ist der Spotpreis für den jeweils nächsten Tag (EEX-Future-Daten sind lizenzpflichtig). Er steht außerdem schon am Vortag fest, Preis- und Positionsfenster sind also um etwa einen Tag gegeneinander verschoben.
2. **Kleine Stichprobe.** Mit 75 Wochenpaaren fällt erst |r| > 0,30 auf (größter von neun Lags; für einen einzelnen, vorab gewählten Lag |r| > 0,22). Auch ein echter Zusammenhang von 0,30 würde nur etwa in der Hälfte der Fälle erkannt. Für r = 0,2 bräuchte man bei einem einzelnen Lag rund 190 Wochen, für r = 0,1 rund 780 (Näherung für unabhängige Wochen).
3. **Aggregierte Wochendaten.** Positionen sind über alle Teilnehmer einer Gruppe und alle Laufzeiten summiert, und es gibt nur einen Schnappschuss pro Woche. Was innerhalb der Woche passiert, ist unsichtbar.
4. **Unterdrückte Gruppen.** Gruppen mit weniger als fünf Personen werden nicht veröffentlicht; im Register stehen dann Nullen, obwohl Positionen existieren. Die Pipeline behandelt sie als fehlend. Betroffen ist `oth` in 75 Wochen des Regimes `mwh_early`; `ope` ist im Hauptfenster nie sichtbar.
5. **Sammel-Veröffentlichungen.** Die Stichtage 27.03.2026 bis 28.08.2026 tragen alle den Veröffentlichungstag 08.09.2026 (ähnliche Sammeltermine gab es 2022 und 2023). Ob die Werte früheren Fassungen entsprechen, ist unbekannt. Die Auswertung läuft deshalb nach Stichtag und sagt nichts darüber, wann Marktteilnehmer die Zahlen kannten.
6. **Datenfehler und Lücken.** Am 30.04.2026 und 05.06.2026 gleichen sich Long und Short nicht aus (Ursache unbekannt, Spalte `flag_unbalanced`). Für den 26.12.2025 gibt es keinen Stichtag, bei SMARD fehlt der Preis für den 21.11.2026.

## Reproduzieren

Voraussetzung: [uv](https://docs.astral.sh/uv/). Befehle im Projektordner (macOS/Linux):

```bash
uv venv --python 3.12 .venv
uv pip install -r requirements.txt
```

**Die Ergebnisse oben nachrechnen** (mit der mitgelieferten `data/clean/weekly.csv`, ohne Datenabruf):

```bash
.venv/bin/python -m pytest
.venv/bin/jupyter nbconvert --to notebook --execute --inplace analysis.ipynb
.venv/bin/jupyter notebook analysis.ipynb    # zum Ansehen
```

**Daten neu laden:**

```bash
.venv/bin/python fetch.py              # lädt nur, was in data/raw/ fehlt
.venv/bin/python fetch.py --refresh    # holt neue Wochen
```

Achtung: `fetch.py` überschreibt `data/clean/weekly.csv`. In einem frischen Klon ist `data/raw/` leer, dann wird der **aktuelle** Registerstand geladen. Die Zahlen können sich dadurch ändern, und einzelne Tests, die den Datenstand vom 08.12.2026 prüfen (die Preislücke am 21.11.2026, die zwei unausgeglichenen Wochen), können fehlschlagen.

## Aufbau

| Datei | Inhalt |
|---|---|
| `fetch.py` | Pipeline: laden, cachen, `weekly.csv` bauen |
| `tests/test_fetch.py` | Tests für Parsing, Zeitzonen, Preisfenster |
| `analysis.ipynb` | Auswertung mit Erklärungen |
| `data/clean/weekly.csv` | eine Zeile pro Stichtag |
| `figures/` | Grafiken, vom Notebook erzeugt |
| `data/raw/` | Rohantworten (nicht im Repository) |
| `validate.py` | Prüfung der Wochentabelle vor dem Veröffentlichen |
| `build_site.py` | baut die Daten der Wochenseite (`site/data/`) |
| `metrics.py` | beschreibende Kennzahlen für die Seite (COT-Index, Z-Score, Richtung, Gesamtposition) |
| `site/` | Wochenseite: `index.html`, `app.js`, `style.css`, uPlot 1.6.32 (MIT) in `site/vendor/` |
| `.github/workflows/weekly.yml` | wöchentliche Action: holen, prüfen, bauen, auf GitHub Pages veröffentlichen |
| `requirements-ci.txt` | Pakete nur für die Action |
| `PLAN_1_2.md` | Plan für den Tab „Strommarkt“ (noch nicht gebaut) |
| `LICENSE` | MIT-Lizenz für den Code |

## Wochenseite

Eine statische Seite zeigt die aktuellen Positionen je Gruppe neben dem Day-Ahead-Preis. Die Ansicht „Kennzahlen“ beschreibt, wo die Positionen im Vergleich zu ihrer eigenen Vergangenheit stehen; sie gibt keine Signale, denn die Auswertung oben fand keinen nachweisbaren Vorlauf. Wochenbetrieb, lokal:

```bash
.venv/bin/python fetch.py --refresh --raw-dir build/raw --out build/weekly.csv
.venv/bin/python validate.py build/weekly.csv --previous site/data/weekly.csv
.venv/bin/python build_site.py build/weekly.csv
open site/index.html
```

`validate.py` und `build_site.py` brechen bei kaputten Daten ab; die Seite bleibt dann auf dem alten Stand.

### Veröffentlichung über GitHub Pages

- Seite: https://davidhahn009-ai.github.io/strom-positionen/
- Repository: https://github.com/davidhahn009-ai/strom-positionen

Die Action `.github/workflows/weekly.yml` aktualisiert die Seite donnerstags früh; sie lässt sich unter „Actions“ auch von Hand starten. Schlägt ein Schritt fehl, bleibt die alte Seite stehen.

Auf GitHub Pages wird nur der Ordner `site/` veröffentlicht. Die README-Links der Seite zeigen dort deshalb nicht auf `../README.md`, sondern auf das Repository: Die Action `.github/workflows/weekly.yml` ruft `build_site.py --repo-url https://github.com/<konto>/<repo>#readme` auf und setzt Konto und Repo-Namen selbst ein. Lokal bleibt der Link `../README.md`.

## Was ich gelernt habe

_Platzhalter, noch auszufüllen:_

- Datenpipelines: …
- Zeitzonen und zeitliche Zuordnung: …
- Datenqualität (Unterdrückung, Lücken, Sammel-Veröffentlichungen): …
- Statistik (Autokorrelation, Permutation, Mehrfachtests): …
- Was mich überrascht hat: …
- Was ich beim nächsten Mal anders machen würde: …
