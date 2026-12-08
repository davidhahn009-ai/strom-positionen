// Baut Tabellen und Diagramme aus window.SITE_DATA (erzeugt von build_site.py).
// Alle Texte aus den Daten werden als textContent gesetzt, nie als HTML.
(function () {
  "use strict";

  const D = window.SITE_DATA;
  const COLORS = { ifi: "#257de0", ifu: "#f47230", oth: "#00b894", com: "#f2a600" };
  const CHART_GROUPS = ["ifi", "ifu", "oth", "com"];
  const INK = "#191919", INK2 = "#666666", GRID = "#e7e7e7", AXIS = "#c2c2c2", MAIN_FILL = "#efecfb";

  // ---------- Formatierung
  const nf = (digits) => new Intl.NumberFormat("de-DE", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const nf0 = nf(0), nf1 = nf(1), nf2 = nf(2);
  const DASH = "–";
  const twh = (mwh, digits = 2) => (mwh == null ? DASH : nf(digits).format(mwh / 1e6));
  const signed = (text, value) => (value != null && value > 0 ? "+" + text : text);
  const eur = (v) => (v == null ? DASH : nf2.format(v) + " €/MWh");
  const dateFmt = new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" });
  const shortDateFmt = new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric" });
  const isoDate = (iso) => dateFmt.format(new Date(iso + "T00:00:00Z"));
  const isoShort = (iso) => shortDateFmt.format(new Date(iso + "T00:00:00Z"));
  const tsDate = (ts) => dateFmt.format(new Date(ts * 1000));
  const berlinDate = (utcIso) => new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(utcIso));
  const toTs = (iso) => Date.parse(iso + "T00:00:00Z") / 1000;

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "class") node.className = value;
      else if (key === "style") Object.assign(node.style, value);
      else node.setAttribute(key, value);
    }
    for (const child of children) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    return node;
  }
  const swatch = (color, dashed) => el("span", { class: "swatch" + (dashed ? " dashed" : ""), style: { background: color } });

  // ---------- Kopf, Datenstand, Links
  const L = D.latest;
  const standText = `letzter Stichtag ${isoDate(L.ref_date)}, Seite gebaut am ${isoShort(D.built_on)}`;
  document.getElementById("stand").textContent = "Datenstand: " + standText;
  document.getElementById("footer-stand").textContent = standText;
  document.querySelectorAll(".repo-link").forEach((a) => a.setAttribute("href", D.repo_url));

  // ---------- Diese Woche
  const statusText = L.status === "NEWT" ? "neue Meldung" : L.status === "AMND" ? "geänderte Meldung" : L.status;
  document.getElementById("woche-meta").textContent =
    `Stichtag ${isoDate(L.ref_date)} · im Register veröffentlicht am ${berlinDate(L.pub_utc)} · ${statusText}` +
    (L.regular_week ? ` · Veränderung gegenüber ${isoShort(L.prev_ref_date)}` : ` · keine Vorwoche im Wochenabstand, daher keine Veränderung`);
  const hinweise = document.getElementById("woche-hinweise");
  L.flags.forEach((text) => hinweise.append(el("li", {}, text)));

  const tbody = document.querySelector("#woche-tabelle tbody");
  for (const row of L.groups) {
    const name = el("td", {}, CHART_GROUPS.includes(row.group) ? swatch(COLORS[row.group]) : "", row.label);
    if (!row.visible) {
      tbody.append(el("tr", {}, name, el("td", { colspan: "5", class: "missing" }, "nicht veröffentlicht (weniger als fünf Akteure)")));
      continue;
    }
    tbody.append(el("tr", {},
      name,
      el("td", { class: "num", title: nf0.format(row.long) + " MWh" }, twh(row.long)),
      el("td", { class: "num", title: nf0.format(row.short) + " MWh" }, twh(row.short)),
      el("td", { class: "num", title: nf0.format(row.net) + " MWh" }, signed(twh(row.net), row.net)),
      el("td", { class: "num" }, row.net_change == null ? DASH : signed(twh(row.net_change), row.net_change)),
      el("td", { class: "num" }, nf0.format(row.persons)),
    ));
  }
  const S = L.speculators;
  document.querySelector("#woche-tabelle tfoot").append(el("tr", {},
    el("td", { colspan: "3" }, "Finanzakteure zusammen (die ersten drei Gruppen)"),
    el("td", { class: "num" }, S.net == null ? DASH : signed(twh(S.net), S.net)),
    el("td", { class: "num" }, S.net_change == null ? DASH : signed(twh(S.net_change), S.net_change)),
    el("td", {}, ""),
  ));
  const preisWoche = `${isoShort(L.price_window_start)} bis ${isoShort(L.ref_date)}`;
  document.getElementById("woche-preis").textContent =
    `Day-Ahead-Preis, Mittel ${preisWoche}: ` +
    (L.price_mean == null ? "fehlt (mindestens ein Tag ohne Preis)" : eur(L.price_mean)) +
    ` · Tagespreis am Stichtag: ${eur(L.price_ref_day)}`;

  // ---------- Änderungen (nur sichtbar, wenn es welche gibt)
  if (D.changes.length) {
    const section = document.getElementById("aenderungen");
    section.hidden = false;
    const body = section.querySelector("tbody");
    for (const c of [...D.changes].reverse()) {
      const what = c.groups.map((g) => g.label);
      if (c.price_changed) what.push("Wochenpreis");
      body.append(el("tr", {},
        el("td", {}, isoShort(c.ref_date)),
        el("td", {}, isoShort(c.detected_on)),
        el("td", {}, berlinDate(c.register_pub_utc) + (c.status === "AMND" ? " (geänderte Meldung)" : "")),
        el("td", {}, what.join(", ")),
      ));
    }
  }

  // ---------- Diagramme
  const T = D.series;
  const legend = (id, items) => {
    const ul = document.getElementById(id);
    items.forEach(([color, label, dashed]) => ul.append(el("li", {}, swatch(color, dashed), label)));
  };
  legend("legend-gruppen", CHART_GROUPS.map((g) => [COLORS[g], D.groups[g]]));
  legend("legend-preis", [[INK, "Wochenmittel bis einschließlich Stichtag"], [INK2, "Tagespreis am Stichtag", true]]);

  // Hover-Tooltip: zeigt die Werte der Woche unter dem Mauszeiger.
  function tooltipPlugin(render) {
    let tip, hovered = false;
    return {
      hooks: {
        init: (u) => {
          tip = el("div", { class: "tip" });
          tip.hidden = true;
          u.over.append(tip);
          u.over.addEventListener("mouseenter", () => { hovered = true; });
          u.over.addEventListener("mouseleave", () => { hovered = false; tip.hidden = true; });
        },
        setCursor: (u) => {
          const i = u.cursor.idx;
          if (!hovered || i == null) { tip.hidden = true; return; }
          tip.replaceChildren(...render(i));
          tip.hidden = false;
          const width = tip.offsetWidth, room = u.over.clientWidth;
          const left = u.cursor.left + 14 + width > room ? u.cursor.left - width - 14 : u.cursor.left + 14;
          tip.style.left = Math.max(0, left) + "px";
          tip.style.top = Math.max(0, Math.min(u.cursor.top - 10, u.over.clientHeight - tip.offsetHeight)) + "px";
        },
      },
    };
  }
  const tipDate = (i) => el("div", { class: "tip-date" }, "Stichtag " + tsDate(T.t[i]));
  const tipFlags = (i) => T.flags[i].map((f) => el("div", { class: "tip-flag" }, "Hinweis: " + f));
  const tipRow = (color, label, value, dashed) =>
    el("div", { class: "tip-row" }, swatch(color, dashed), label + ": ", el("span", { class: "num" }, value));

  // Hinterlegt das Hauptfenster (ab dem Tag, ab dem alle Gruppen sichtbar sind).
  function mainWindowPlugin() {
    const start = toTs(D.main_start);
    return {
      hooks: {
        drawClear: (u) => {
          const x0 = Math.max(u.bbox.left, u.valToPos(start, "x", true));
          const x1 = u.bbox.left + u.bbox.width;
          if (x1 <= x0) return;
          u.ctx.save();
          u.ctx.fillStyle = MAIN_FILL;
          u.ctx.fillRect(x0, u.bbox.top, x1 - x0, u.bbox.height);
          u.ctx.restore();
        },
      },
    };
  }

  // Deutsche Monats- und Wochentagsnamen für die Zeitachse
  const DE_NAMES = {
    MMMM: ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"],
    MMM: ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
    WWWW: ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"],
    WWW: ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"],
  };
  const axisStyle ={ stroke: INK2, grid: { stroke: GRID, width: 1 }, ticks: { stroke: AXIS, width: 1 } };
  const charts = [];
  function makeChart(id, height, series, data, yLabel, yFormat, plugins, yRange) {
    const target = document.getElementById(id);
    const chart = new uPlot({
      width: target.clientWidth,
      height,
      tzDate: (ts) => uPlot.tzDate(new Date(ts * 1e3), "Etc/UTC"),
      fmtDate: (tpl) => uPlot.fmtDate(tpl, DE_NAMES),
      cursor: { sync: { key: "wochen" }, points: { size: 8 }, drag: { x: false, y: false } },
      legend: { show: false },
      scales: yRange ? { x: { time: true }, y: { range: yRange } } : { x: { time: true } },
      axes: [
        { ...axisStyle },
        { ...axisStyle, label: yLabel, labelSize: 22, size: 60, values: (u, vals) => vals.map(yFormat) },
      ],
      series: [{}, ...series],
      plugins,
    }, data, target);
    charts.push([chart, target, height]);
    return chart;
  }

  const lineFor = (g) => ({ label: D.groups[g], stroke: COLORS[g], width: 2, spanGaps: false, points: { show: false } });
  const toTwh = (arr) => arr.map((v) => (v == null ? null : v / 1e6));

  makeChart("chart-net", 300, CHART_GROUPS.map(lineFor),
    [T.t, ...CHART_GROUPS.map((g) => toTwh(T[g + "_net"]))],
    "Netto in TWh", (v) => nf0.format(v),
    [mainWindowPlugin(), tooltipPlugin((i) => [
      tipDate(i),
      ...CHART_GROUPS.map((g) => {
        const net = T[g + "_net"][i], persons = T[g + "_persons"][i];
        const text = net == null ? "nicht veröffentlicht" : `${signed(twh(net), net)} TWh · ${nf0.format(persons)} Akteure`;
        return tipRow(COLORS[g], D.groups[g], text);
      }),
      ...tipFlags(i),
    ])]);

  makeChart("chart-persons", 180, CHART_GROUPS.map(lineFor),
    [T.t, ...CHART_GROUPS.map((g) => T[g + "_persons"])],
    "Akteure", (v) => nf0.format(v),
    [mainWindowPlugin(), tooltipPlugin((i) => [
      tipDate(i),
      ...CHART_GROUPS.map((g) => tipRow(COLORS[g], D.groups[g], T[g + "_persons"][i] == null ? "nicht veröffentlicht" : nf0.format(T[g + "_persons"][i]))),
    ])]);

  makeChart("chart-price", 240, [
    { label: "Wochenmittel", stroke: INK, width: 2, spanGaps: false, points: { show: false } },
    { label: "Tagespreis am Stichtag", stroke: INK2, width: 1.5, dash: [4, 3], spanGaps: false, points: { show: false } },
  ], [T.t, T.price_mean, T.price_ref_day],
    "€/MWh", (v) => nf0.format(v),
    [tooltipPlugin((i) => [
      tipDate(i),
      tipRow(INK, "Wochenmittel", T.price_mean[i] == null ? "fehlt" : eur(T.price_mean[i])),
      tipRow(INK2, "Tagespreis am Stichtag", eur(T.price_ref_day[i]), true),
    ])]);


  // ---------- Kennzahlen (Version 1.1)
  const K = D.metrics;
  const gwh = (mwh) => (mwh == null ? DASH : nf1.format(mwh / 1e3));
  document.getElementById("kz-caption").textContent =
    `Stand am Stichtag ${isoDate(K.ref_date)}. Ein Strich heißt: zu wenig Wochen seit dem Startpunkt der Reihe, oder Werte fehlen.`;
  const lage = document.querySelector("#kz-lage tbody");
  const groesse = document.querySelector("#kz-groesse tbody");
  for (const r of K.rows) {
    const z = r.z52 == null ? DASH : nf2.format(r.z52);
    let direction = DASH;
    if (r.divergence != null) direction = r.divergence ? "gegenläufig" : "gleichläufig";
    // Der volle Hinweis steht in der ersten Tabelle, in der zweiten nur ein Verweis.
    const label = (short) => {
      const cell = el("td", {}, r.label);
      if (r.main) cell.append(el("span", { class: "tag" }, "Hauptkennzahl"));
      if (r.note) cell.append(el("div", { class: "row-note" }, short ? "Nur eingeschränkt aussagekräftig (siehe oben)." : r.note));
      return cell;
    };
    lage.append(el("tr", { class: r.main ? "main-row" : "" },
      label(),
      el("td", { class: "num" }, r.net == null ? DASH : signed(twh(r.net), r.net)),
      el("td", { class: "num" }, r.cot52 == null ? DASH : nf0.format(r.cot52)),
      el("td", { class: "num" }, r.cot156 == null ? DASH : nf0.format(r.cot156)),
      el("td", { class: "num" + (r.z_marked ? " marked" : "") }, r.z_marked ? "◆ " + z : z),
    ));
    groesse.append(el("tr", { class: r.main ? "main-row" : "" },
      label(true),
      el("td", { class: "num" }, r.d12 == null ? DASH : signed(twh(r.d12), r.d12)),
      el("td", {}, direction),
      el("td", { class: "num" }, r.persons == null ? DASH : nf0.format(r.persons)),
      el("td", { class: "num" }, gwh(r.gross_per_actor)),
    ));
  }
  if (K.price_d12 == null) {
    const note = document.getElementById("kz-richtung");
    note.hidden = false;
    note.textContent = "Richtung ggü. Preis: diese Woche nicht berechenbar, weil das Day-Ahead-Wochenmittel am Stichtag oder 12 Wochen davor fehlt.";
  }
  const oi = K.oi;
  const oiChange = (w) => oi["d" + w] == null ? DASH :
    `${signed(twh(oi["d" + w]), oi["d" + w])}\u00a0TWh (${signed(nf1.format(oi["d" + w + "_pct"]), oi["d" + w + "_pct"])}\u00a0%)`;
  document.getElementById("kz-oi").textContent =
    `Gesamtposition (Summe Long) am Stichtag: ${oi.total == null ? DASH : twh(oi.total) + "\u00a0TWh"} · ` +
    `Veränderung 4 Wochen: ${oiChange(4)} · 12 Wochen: ${oiChange(12)}`;

  const H = K.history;
  const VIOLET = "#6a4ce2";
  const cotSeries = [
    ["spec_ifi_ifu_cot156", "ohne Sonstige (ifi + ifu), 3 Jahre", VIOLET, true],
    ["spec_ifi_ifu_cot52", "ohne Sonstige (ifi + ifu), 52 Wochen", VIOLET, false],
    ["spec_cot52", "Finanzakteure (ifi + ifu + oth), 52 Wochen", INK, false],
  ];
  legend("legend-kz", cotSeries.map(([, label, color, dashed]) => [color, label, dashed]));
  makeChart("chart-cot", 220,
    cotSeries.map(([, label, color, dashed]) => ({ label, stroke: color, width: dashed ? 1.5 : 2, dash: dashed ? [4, 3] : undefined, spanGaps: false, points: { show: false } })),
    [H.t, ...cotSeries.map(([key]) => H[key])],
    "COT-Index", (v) => nf0.format(v),
    [tooltipPlugin((i) => [
      el("div", { class: "tip-date" }, "Stichtag " + tsDate(H.t[i])),
      ...cotSeries.map(([key, label, color, dashed]) => tipRow(color, label, H[key][i] == null ? DASH : nf0.format(H[key][i]), dashed)),
    ])],
    [0, 100]);

  // ---------- Tabs: Auswahl über den URL-Anker, z. B. index.html#kennzahlen
  const TAB_IDS = ["woche", "positionen", "kennzahlen", "daten"];
  const resizeCharts = () => charts.forEach(([c, target, h]) => {
    if (target.clientWidth > 0) c.setSize({ width: target.clientWidth, height: h });
  });
  function showTab() {
    const wanted = location.hash.slice(1);
    const active = TAB_IDS.includes(wanted) ? wanted : TAB_IDS[0];
    for (const id of TAB_IDS) {
      // Die Bereiche heißen "panel-…", damit der Browser beim Anker nicht in die Seite springt.
      document.getElementById("panel-" + id).hidden = id !== active;
      const link = document.getElementById("tab-" + id);
      if (id === active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    resizeCharts(); // Diagramme in vorher verborgenen Tabs haben erst jetzt eine Breite
  }
  document.body.classList.add("has-tabs");
  window.addEventListener("hashchange", () => { showTab(); window.scrollTo(0, 0); });
  showTab();

  // Diagramme an die Fensterbreite anpassen
  let resizeTimer;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(resizeCharts, 100);
  });

})();
