"use strict";
(function () {
  const TONE_WORD = { good: "Positive", bad: "Negative", warn: "Caution", neutral: "Neutral" };
  const SVG_NS = "http://www.w3.org/2000/svg";

  function el(tag, props, ...kids) {
    const node = document.createElement(tag);
    for (const key in props || {}) {
      if (key === "class") node.className = props[key];
      else node.setAttribute(key, props[key]);
    }
    for (const kid of kids.flat()) if (kid != null) node.append(kid);
    return node;
  }
  function svg(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const key in attrs || {}) node.setAttribute(key, attrs[key]);
    return node;
  }
  async function getJSON(url) {
    const response = await fetch(url);
    if (!response.ok) {
      let message = "Request failed (" + response.status + ")";
      try { message = (await response.json()).detail || message; } catch (e) { /* keep default */ }
      throw new Error(message);
    }
    return response.json();
  }

  const num = (v, d) => v == null ? "n/a" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d == null ? 0 : d, minimumFractionDigits: d == null ? 0 : d });
  const signed = (v, d) => v == null ? "n/a" : (v > 0 ? "+" : "") + num(v, d == null ? 2 : d);
  const crore = (v) => v == null ? "n/a" : (v > 0 ? "+" : v < 0 ? "-" : "") + "₹" + num(Math.abs(v), 0) + " Cr";

  // A chip says the tone in words as well as colour.
  function chip(tone, text) {
    return el("span", { class: "chip tone-" + (tone || "neutral") }, text || TONE_WORD[tone] || "Neutral");
  }
  function card(number, title, ...body) {
    return el("section", { class: "m-card" }, el("h2", null, el("span", { class: "m-num" }, number + "."), " " + title), body);
  }
  function list(items) {
    return el("ul", { class: "m-list" }, items.map((t) => el("li", null, t)));
  }
  function table(head, rows, numericFrom) {
    const from = numericFrom == null ? 1 : numericFrom;
    return el("div", { class: "m-table-wrap" }, el("table", { class: "m-table" },
      el("thead", null, el("tr", null, head.map((h, i) => el("th", { scope: "col", class: i >= from ? "r" : "" }, h)))),
      el("tbody", null, rows.map((row) => el("tr", null, row.map((cell, i) => el("td", { class: i >= from ? "r" : "" }, cell)))))));
  }

  function chart(m) {
    const c = m.chart;
    if (!c || !c.close || c.close.length < 2) return null;
    const W = 640, H = 220, L = 52, R = 10, T = 10, B = 24;
    const all = [].concat(c.close, c.sma20, c.sma50).filter((v) => v != null);
    let lo = Math.min(...all), hi = Math.max(...all);
    const pad = (hi - lo) * 0.05 || 1; lo -= pad; hi += pad;
    const n = c.close.length;
    const x = (i) => L + (i / (n - 1)) * (W - L - R);
    const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    const path = (series, cls, dash) => {
      let d = "";
      series.forEach((v, i) => { if (v != null) d += (d && series[i - 1] != null ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); });
      return svg("path", { d, class: cls, fill: "none", "stroke-dasharray": dash || "none" });
    };
    const root = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "m-chart", role: "img",
      "aria-label": m.name + " closing price with 20 and 50 day averages, last " + n + " sessions" });
    for (let k = 0; k <= 3; k++) {
      const v = lo + ((hi - lo) * k) / 3;
      root.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "grid" }));
      const label = svg("text", { x: L - 6, y: y(v) + 4, class: "axis", "text-anchor": "end" });
      label.textContent = num(v, 0);
      root.append(label);
    }
    [0, n - 1].forEach((i) => {
      const label = svg("text", { x: x(i), y: H - 6, class: "axis", "text-anchor": i === 0 ? "start" : "end" });
      label.textContent = c.dates[i];
      root.append(label);
    });
    root.append(path(c.sma50, "l-sma50", "2 4"), path(c.sma20, "l-sma20", "7 4"), path(c.close, "l-close"));
    return el("figure", { class: "m-figure" }, root,
      el("figcaption", null, el("span", { class: "key k-close" }, "Close"), el("span", { class: "key k-sma20" }, "20-day average"),
        el("span", { class: "key k-sma50" }, "50-day average")));
  }

  function indexBlock(m) {
    if (!m.ok) return el("div", { class: "m-index" }, el("h3", null, m.name), el("p", { class: "muted" }, m.error || "No data for this index."));
    const t = m.trend;
    return el("div", { class: "m-index" },
      el("h3", null, m.name, " ", chip(t.tone, t.label)),
      el("p", { class: "m-big" }, num(m.close, 2), " ",
        el("span", { class: m.change_pct >= 0 ? "up" : "down" }, signed(m.change, 2) + " (" + signed(m.change_pct, 2) + "%)")),
      el("p", { class: "muted" }, "As of " + m.as_of + ". Last 5 / 20 / 60 sessions: " +
        [m.returns["5d"], m.returns["20d"], m.returns["60d"]].map((v) => signed(v, 1) + "%").join(" / ") + "."),
      el("p", { class: "muted" }, "52-week range " + num(m.low_52w) + " to " + num(m.high_52w) + " (" + signed(m.from_high_pct, 1) + "% from the high)."),
      chart(m),
      el("p", { class: "muted" }, "Reference levels (yesterday's pivots): support " + num(m.pivots.S1) + " / " + num(m.pivots.S2) +
        ", resistance " + num(m.pivots.R1) + " / " + num(m.pivots.R2) + "."));
  }

  function signalsTable(block) {
    if (!block || !block.ok) return el("p", { class: "muted" }, "Not available.");
    return table(["Indicator", "Value", "What it says"],
      block.signals.map((s) => [s.indicator, s.value, el("span", null, chip(s.tone), " " + s.reading)]), 1);
  }

  function setupList(items) {
    return el("div", null, items.map((s) => {
      const lv = s.levels;
      return el("div", { class: "m-setup" },
        el("h4", null, s.setup, " ", chip(s.bias === "bullish" ? "good" : s.bias === "bearish" ? "bad" : "neutral", s.bias),
          s.counter_trend ? el("span", { class: "chip tone-warn" }, "Against the trend") : null),
        list(s.why),
        lv ? el("p", { class: "m-levels" }, "Reference " + num(lv.reference) + " · stop " + num(lv.stop) + " · targets " +
          num(lv.target1) + " and " + num(lv.target2) + " · reward:risk " + num(lv.reward_risk, 2)) : null);
    }));
  }

  function render(r) {
    document.getElementById("meta").textContent = "Prices as of " + (r.as_of || "n/a") + ". Built " +
      new Date(r.generated_at).toLocaleString("en-IN") + ".";
    document.getElementById("disclaimer").textContent = r.disclaimer || "";
    const h = r.headline;
    document.getElementById("headline").replaceChildren(
      el("p", { class: "m-headline-text" }, h.text),
      el("p", null, "Trend ", chip(h.direction_tone, h.direction), " Risk ", chip(h.risk_tone, h.risk)));

    const out = [];
    const problems = (r.problems || []).concat(r.notes || []);
    if (problems.length) out.push(el("section", { class: "m-card m-notes" }, el("h2", null, "Heads up"), list(problems)));

    const d = r.direction;
    out.push(card(1, "Market direction",
      el("p", { class: "m-big" }, "Overall: ", chip(d.tone, d.label)),
      el("p", null, d.text),
      table(["Trend rule", "Nifty 50", "Bank Nifty"], d.rules.map((rule) => [rule.text,
        rule.nifty == null ? "n/a" : rule.nifty ? "Yes" : "No", rule.banknifty == null ? "n/a" : rule.banknifty ? "Yes" : "No"]), 1),
      d.confirmations && d.confirmations.length ? el("div", null, el("h3", null, "Do other signals agree?"),
        el("ul", { class: "m-list" }, d.confirmations.map((c) => el("li", null, chip(c.tone), " " + c.text)))) : null));

    out.push(card(2, "Nifty 50", indexBlock(r.nifty)));
    out.push(card(3, "Bank Nifty", indexBlock(r.banknifty)));

    const vix = r.technicals.vix;
    out.push(card(4, "Technical indicators",
      vix && vix.ok ? el("p", null, "India VIX ", el("strong", null, num(vix.level, 1)), " ", chip(vix.tone, vix.label), " " + vix.reading) :
        el("p", { class: "muted" }, "India VIX is not available."),
      el("h3", null, "Nifty 50"), signalsTable(r.technicals.nifty),
      el("h3", null, "Bank Nifty"), signalsTable(r.technicals.banknifty)));

    const f = r.flows;
    out.push(card(5, "FII / DII activity",
      f && f.ok ? el("div", null,
        el("p", null, chip(f.tone), " " + f.reading),
        table(["Date", "FII net", "DII net"], f.recent.slice().reverse().map((row) => [row.date, crore(row.fii_net), crore(row.dii_net)]), 1),
        el("p", { class: "muted" }, "Last " + f.cumulative.days + " sessions: FII " + crore(f.cumulative.fii_net) + ", DII " + crore(f.cumulative.dii_net) + ". Cash market, rupees crore."))
        : el("p", { class: "muted" }, (f && f.error) || "FII/DII data is not available. Use --fii-dii-file or FII_DII_FILE with a CSV.")));

    const o = r.opportunities;
    out.push(card(6, "Trading opportunity",
      el("p", { class: "muted" }, "Education only. These describe what the charts show, not what you should trade."),
      el("h3", null, "Nifty 50"), setupList(o.nifty),
      el("h3", null, "Bank Nifty"), setupList(o.banknifty),
      o.watchlist && o.watchlist.length ? el("div", null, el("h3", null, "Fundamentally strong stocks (no timing signal)"),
        list(o.watchlist.map((w) => w.symbol + " · " + w.name + " · score " + w.score))) : null,
      list(o.notes)));

    const k = r.risk;
    out.push(card(7, "Risk assessment",
      el("p", { class: "m-big" }, "Risk level: ", chip(k.tone, k.level), " ", el("span", { class: "muted" }, k.points + " of " + k.max_points + " risk points")),
      el("ul", { class: "m-list" }, k.reasons.map((x) => el("li", null, chip(x.tone), " " + x.text))),
      list(k.notes)));

    document.getElementById("sections").replaceChildren(...out);
  }

  const button = document.getElementById("refresh");
  const status = document.getElementById("status");
  async function load(refresh) {
    button.disabled = true;
    status.textContent = refresh ? "Fetching fresh data. This can take 10 to 30 seconds…" : "Loading the report. The first time can take 10 to 30 seconds…";
    try {
      render(await getJSON("/api/market-report" + (refresh ? "?refresh=true" : "")));
      status.textContent = "";
    } catch (error) {
      status.textContent = error.message;
      document.getElementById("meta").textContent = "The report could not be built.";
    } finally {
      button.disabled = false;
    }
  }
  button.addEventListener("click", () => load(true));
  load(false);
})();
