"use strict";

(function () {
  const CATS = [
    ["growth", "Growth"],
    ["health", "Health"],
    ["efficiency", "Efficiency"],
    ["ownership", "Promoter holding"],
    ["valuation", "Valuation"],
  ];
  const SHORT = { growth: "Growth", health: "Health", efficiency: "Efficiency", ownership: "Holding", valuation: "Valuation" };

  const state = {
    profiles: [],
    profile: "balanced",
    data: null,
    sort: { key: "rank", dir: 1 },
    expanded: null,
    count: "5",
    sector: "",
    query: "",
    request: 0,
    companies: {}, // symbol -> detail payload, so a row opens instantly the second time
  };

  const $ = (id) => document.getElementById(id);

  // ---------- small helpers (text is always set as text, never as HTML) ----------
  function el(tag, attrs, ...kids) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const kid of kids.flat()) {
      if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
    }
    return node;
  }

  const SVG_NS = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, ...kids) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    for (const kid of kids.flat()) if (kid) node.append(kid);
    return node;
  }

  async function getJSON(url) {
    const response = await fetch(url, { headers: { Accept: "application/json" } });
    if (!response.ok) {
      let message = response.statusText || "Request failed";
      try {
        const body = await response.json();
        if (body && body.detail) message = body.detail;
      } catch (ignore) { /* keep the status text */ }
      throw new Error(message);
    }
    return response.json();
  }

  const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" });
  const monthFmt = new Intl.DateTimeFormat("en-IN", { month: "short", year: "2-digit" });
  const croreFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const priceFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

  function parseDate(text) {
    return text.length <= 10 ? new Date(text + "T00:00:00") : new Date(text);
  }

  function setStatus(text, isError, retry) {
    const box = $("status");
    box.className = "status" + (isError ? " error" : "");
    box.replaceChildren(text);
    if (retry) box.append(el("button", { type: "button", onclick: retry }, "Try again"));
  }

  // ---------- profile buttons and weights ----------
  function buildProfileButtons() {
    const group = $("profiles");
    group.replaceChildren();
    for (const profile of state.profiles) {
      group.append(
        el("button", {
          type: "button",
          "data-profile": profile.key,
          "aria-pressed": String(profile.key === state.profile),
          onclick: () => choose(profile.key),
        }, profile.label)
      );
    }
  }

  function markSelectedProfile() {
    for (const button of $("profiles").children) {
      button.setAttribute("aria-pressed", String(button.dataset.profile === state.profile));
    }
    const profile = state.profiles.find((item) => item.key === state.profile);
    if (!profile) return;
    $("profile-desc").textContent = profile.description;
    const bar = el("div", { class: "weights-bar", role: "img", "aria-label": "How much each check counts" });
    const key = el("ul", { class: "weights-key" });
    for (const [name] of CATS) {
      const share = Math.round(profile.weights[name] * 100);
      const segment = el("span", { title: SHORT[name] + " " + share + "%" });
      segment.style.width = share + "%";
      segment.style.opacity = String(0.35 + 0.65 * profile.weights[name] / 0.45);
      bar.append(segment);
      key.append(el("li", {}, SHORT[name] + " ", el("b", {}, share + "%")));
    }
    $("weights").replaceChildren(bar, key);
  }

  function choose(key) {
    if (key === state.profile && state.data) return;
    state.profile = key;
    state.expanded = null;
    history.replaceState(null, "", "#" + key);
    markSelectedProfile();
    load();
  }

  // ---------- loading ----------
  async function load() {
    const token = ++state.request; // a slow answer must not overwrite a newer click
    $("table").parentElement.classList.add("loading");
    setStatus("Ranking…");
    try {
      const data = await getJSON("/api/ranking?profile=" + encodeURIComponent(state.profile));
      if (token !== state.request) return;
      state.data = data;
      fillSectors();
      render();
    } catch (error) {
      if (token !== state.request) return;
      setStatus("Could not load the ranking: " + error.message, true, load);
    } finally {
      if (token === state.request) $("table").parentElement.classList.remove("loading");
    }
  }

  function fillSectors() {
    const select = $("sector");
    const sectors = Array.from(new Set(state.data.ranked.map((row) => row.sector).filter(Boolean))).sort();
    if (state.sector && !sectors.includes(state.sector)) state.sector = "";
    select.replaceChildren(el("option", { value: "" }, "All sectors"), ...sectors.map((name) => el("option", { value: name }, name)));
    select.value = state.sector;
  }

  // ---------- which rows to show ----------
  function visibleRows() {
    const query = state.query.trim().toLowerCase();
    let rows = state.data.ranked.slice();
    if (state.sector) rows = rows.filter((row) => row.sector === state.sector);
    if (query) {
      rows = rows.filter((row) => row.symbol.toLowerCase().includes(query) || row.name.toLowerCase().includes(query));
    }
    rows.sort((a, b) => a.rank - b.rank);
    // "Top 5" always means the five best by overall rank; a search shows every match.
    if (!query && state.count !== "all") rows = rows.slice(0, Number(state.count));
    const { key, dir } = state.sort;
    if (key !== "rank") {
      rows.sort((a, b) => {
        const x = a.scores[key], y = b.scores[key];
        if (x === null && y === null) return a.rank - b.rank;
        if (x === null) return 1; // companies with no data for this check always go last
        if (y === null) return -1;
        return (x - y) * dir || a.rank - b.rank;
      });
    } else if (dir === -1) {
      rows.reverse();
    }
    return rows;
  }

  // ---------- table ----------
  function scoreCell(value) {
    const cell = el("td", { class: "cat" });
    if (value === null) {
      cell.append(el("span", { class: "heat na" }, "n/a"));
    } else {
      const badge = el("span", { class: "heat" }, String(Math.round(value)));
      badge.style.setProperty("--hue", String(Math.round(6 + value * 1.32)));
      cell.append(badge);
    }
    return cell;
  }

  function meter(value) {
    const bar = el("div", { class: "meter" });
    const fill = el("span");
    fill.style.width = Math.max(0, Math.min(100, value || 0)) + "%";
    bar.append(fill);
    return bar;
  }

  function renderRow(row) {
    const open = state.expanded === row.symbol;
    const tr = el("tr", { class: "row" + (open ? " open" : ""), onclick: () => toggle(row.symbol) });
    tr.append(
      el("td", { class: "rank" }, String(row.rank)),
      el("td", { class: "company" },
        el("button", {
          type: "button", class: "toggle",
          "aria-expanded": String(open), "aria-controls": "detail-" + row.symbol,
        },
          el("span", { class: "sym" }, row.symbol),
          el("span", { class: "nm" }, row.name),
          row.sector ? el("span", { class: "sec" }, row.sector) : null)),
      el("td", { class: "total" }, el("div", { class: "total-cell" }, el("span", { class: "num" }, row.total.toFixed(1)), meter(row.total))),
      ...CATS.map(([name]) => scoreCell(row.scores[name]))
    );
    return tr;
  }

  function render() {
    const data = state.data;
    const body = $("rows");
    body.replaceChildren();

    const fetched = data.financials_fetched_at ? "Financials fetched " + dateFmt.format(parseDate(data.financials_fetched_at)) : "No financials loaded yet";
    const prices = data.latest_price_date ? " · Prices to " + dateFmt.format(parseDate(data.latest_price_date)) : "";
    $("meta").textContent = fetched + prices + " · " + data.counts.ranked + " ranked" + (data.counts.skipped ? ", " + data.counts.skipped + " skipped" : "");
    $("disclaimer").textContent = data.disclaimer;

    if (data.counts.companies === 0) {
      body.append(el("tr", {}, el("td", { colspan: 8, class: "empty" },
        "No financial data yet. In a terminal run ", el("code", {}, "python -m analyzer.cli load-universe"),
        " then ", el("code", {}, "python -m analyzer.cli load-fundamentals"), ", and reload this page.")));
      setStatus("");
      updateSortHeaders();
      return;
    }

    const rows = visibleRows();
    for (const row of rows) {
      body.append(renderRow(row));
      if (state.expanded === row.symbol) body.append(renderDetail(row));
    }
    if (rows.length === 0) {
      body.append(el("tr", {}, el("td", { colspan: 8, class: "empty" }, "No companies match this search.")));
    }
    if (state.expanded && !rows.some((row) => row.symbol === state.expanded)) state.expanded = null;

    const query = state.query.trim();
    const limited = !query && state.count !== "all";
    setStatus(query
      ? rows.length + " match" + (rows.length === 1 ? "" : "es") + " for “" + query + "” (showing all matches, not just the top)"
      : "Showing " + rows.length + (limited ? " best" : "") + " of " + data.counts.ranked + " ranked companies" + (state.sector ? " in " + state.sector : "") + ".");

    const skipped = $("skipped");
    skipped.hidden = data.unranked.length === 0;
    $("skipped-summary").textContent = data.unranked.length + " compan" + (data.unranked.length === 1 ? "y" : "ies") + " skipped for too little data";
    $("skipped-list").textContent = data.unranked.map((item) => item.symbol).join(", ");
    updateSortHeaders();
  }

  function updateSortHeaders() {
    for (const th of document.querySelectorAll("th[data-sort]")) {
      const active = th.dataset.sort === state.sort.key;
      if (active) th.setAttribute("aria-sort", state.sort.dir === 1 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    }
  }

  function sortBy(key) {
    if (state.sort.key === key) state.sort.dir = -state.sort.dir;
    else state.sort = { key, dir: key === "rank" ? 1 : -1 }; // scores: best first
    if (state.data) render();
  }

  function toggle(symbol) {
    state.expanded = state.expanded === symbol ? null : symbol;
    render();
  }

  // ---------- detail panel ----------
  function renderDetail(row) {
    const left = el("div", {}, el("h3", {}, "Scores"));
    const list = el("ul", { class: "cats" });
    for (const [name, label] of CATS) {
      const value = row.scores[name];
      list.append(el("li", {},
        el("div", { class: "cat-head" }, el("span", {}, label), el("span", {}, value === null ? "n/a" : String(Math.round(value)))),
        meter(value),
        el("p", { class: "fact" }, row.facts[name] || (value === null ? "No data yet" : ""))));
    }
    left.append(list);

    const reasons = el("div", { class: "reasons" },
      el("h3", {}, "Strengths"),
      el("ul", { class: "good" }, listItems(row.strengths, "Nothing stood out strongly.")),
      el("h3", {}, "Risks to know"),
      el("ul", { class: "bad" }, listItems(row.risks, "None flagged by the rules.")));

    const charts = el("div", { class: "charts", "data-for": row.symbol }, el("p", { class: "muted" }, "Loading charts…"));
    const cell = el("td", { colspan: 8 }, el("div", { class: "panel" }, left, reasons, charts));
    const tr = el("tr", { class: "detail", id: "detail-" + row.symbol }, cell);

    if (state.companies[row.symbol]) fillCharts(charts, state.companies[row.symbol]);
    else loadCompany(row.symbol);
    return tr;
  }

  function listItems(items, fallback) {
    return items.length ? items.map((text) => el("li", {}, text)) : [el("li", { class: "none" }, fallback)];
  }

  async function loadCompany(symbol) {
    try {
      state.companies[symbol] = await getJSON("/api/company/" + encodeURIComponent(symbol));
    } catch (error) {
      const target = document.querySelector('.charts[data-for="' + CSS.escape(symbol) + '"]');
      if (target) target.replaceChildren(el("p", { class: "muted" }, "Could not load charts: " + error.message));
      return;
    }
    const target = document.querySelector('.charts[data-for="' + CSS.escape(symbol) + '"]');
    if (target) fillCharts(target, state.companies[symbol]);
  }

  function fillCharts(target, company) {
    target.replaceChildren(financialsChart(company.fundamentals), priceChart(company.prices));
  }

  // ---------- charts (plain SVG) ----------
  function financialsChart(rows) {
    const box = el("figure", { class: "chart", style: "margin:0" });
    const usable = rows.filter((row) => row.revenue !== null || row.net_profit !== null);
    if (!usable.length) {
      box.append(el("p", { class: "muted" }, "No yearly financials loaded for this company."));
      return box;
    }
    const W = 360, H = 170, left = 8, right = 8, top = 10, bottom = 24;
    const values = usable.flatMap((row) => [row.revenue, row.net_profit]).filter((v) => v !== null);
    const high = Math.max(0, ...values), low = Math.min(0, ...values);
    const y = (v) => top + (high - v) / (high - low || 1) * (H - top - bottom);
    const slot = (W - left - right) / usable.length;
    const barW = Math.min(26, slot / 2.6);
    const chart = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Revenue and net profit by year, in rupees crore" });
    chart.append(svg("line", { class: "ax", x1: left, x2: W - right, y1: y(0), y2: y(0) }));
    usable.forEach((row, index) => {
      const cx = left + slot * index + slot / 2;
      const label = monthFmt.format(parseDate(row.period_end));
      const bars = [["bar-rev", row.revenue, -barW - 1, "Revenue"], [row.net_profit !== null && row.net_profit < 0 ? "bar-loss" : "bar-profit", row.net_profit, 1, "Net profit"]];
      for (const [cls, value, dx, name] of bars) {
        if (value === null) continue;
        const top0 = Math.min(y(value), y(0));
        const bar = svg("rect", { class: cls, x: cx + dx, y: top0, width: barW, height: Math.max(1, Math.abs(y(value) - y(0))), rx: 2 });
        bar.append(svg("title", {}, document.createTextNode(label + " · " + name + ": ₹" + croreFmt.format(value) + " Cr")));
        chart.append(bar);
      }
      const text = svg("text", { class: "lbl", x: cx, y: H - 8, "text-anchor": "middle" });
      text.textContent = label;
      chart.append(text);
    });
    box.append(
      el("h3", {}, "Yearly financials (₹ crore)"),
      el("div", { class: "legend" }, el("span", {}, el("i", { class: "bar-rev", style: "background:var(--accent);opacity:.55" }), "Revenue"), el("span", {}, el("i", { style: "background:var(--accent)" }), "Net profit")),
      chart);
    const last = usable[usable.length - 1];
    box.append(el("p", { class: "caption" }, "Latest year: revenue " + (last.revenue === null ? "n/a" : "₹" + croreFmt.format(last.revenue) + " Cr") + ", net profit " + (last.net_profit === null ? "n/a" : "₹" + croreFmt.format(last.net_profit) + " Cr") + ". Hover a bar for its value."));
    return box;
  }

  function priceChart(prices) {
    const box = el("figure", { class: "chart", style: "margin:0" });
    box.append(el("h3", {}, "Share price, last year (₹)"));
    if (prices.length < 2) {
      box.append(el("p", { class: "muted" }, "No price history loaded. Run python -m analyzer.cli load-prices."));
      return box;
    }
    const W = 360, H = 170, left = 8, right = 8, top = 14, bottom = 24;
    const closes = prices.map((p) => p.c);
    const low = Math.min(...closes), high = Math.max(...closes);
    const x = (i) => left + (i / (prices.length - 1)) * (W - left - right);
    const y = (v) => top + (high - v) / (high - low || 1) * (H - top - bottom);
    const points = prices.map((p, i) => x(i).toFixed(1) + "," + y(p.c).toFixed(1));
    const chart = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Closing price over the last year" });
    chart.append(
      svg("polygon", { class: "price-area", points: points.join(" ") + " " + x(prices.length - 1).toFixed(1) + "," + (H - bottom) + " " + left + "," + (H - bottom) }),
      svg("polyline", { class: "price-line", points: points.join(" ") }),
      svg("circle", { class: "price-dot", cx: x(prices.length - 1), cy: y(closes[closes.length - 1]), r: 3 }));
    const labels = [
      [left, H - 8, "start", dateFmt.format(parseDate(prices[0].d))],
      [W - right, H - 8, "end", dateFmt.format(parseDate(prices[prices.length - 1].d))],
    ];
    for (const [lx, ly, anchor, content] of labels) {
      const text = svg("text", { class: "lbl", x: lx, y: ly, "text-anchor": anchor });
      text.textContent = content;
      chart.append(text);
    }
    box.append(chart, el("p", { class: "caption" }, "Latest ₹" + priceFmt.format(closes[closes.length - 1]) + " · range ₹" + priceFmt.format(low) + " to ₹" + priceFmt.format(high) + ". Source: Yahoo Finance (unofficial)."));
    return box;
  }

  // ---------- start ----------
  async function init() {
    $("count").addEventListener("change", (event) => { state.count = event.target.value; if (state.data) render(); });
    $("sector").addEventListener("change", (event) => { state.sector = event.target.value; if (state.data) render(); });
    $("search").addEventListener("input", (event) => { state.query = event.target.value; if (state.data) render(); });
    for (const th of document.querySelectorAll("th[data-sort]")) {
      th.querySelector("button").addEventListener("click", () => sortBy(th.dataset.sort));
    }
    window.addEventListener("hashchange", () => {
      const key = location.hash.slice(1);
      if (state.profiles.some((p) => p.key === key)) choose(key);
    });
    try {
      state.profiles = await getJSON("/api/profiles");
    } catch (error) {
      setStatus("Could not reach the app's server: " + error.message, true, () => location.reload());
      return;
    }
    const fromLink = location.hash.slice(1);
    if (state.profiles.some((p) => p.key === fromLink)) state.profile = fromLink;
    buildProfileButtons();
    markSelectedProfile();
    load();
  }

  init();
})();
