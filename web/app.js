"use strict";

const copy = {
  title: "期权敞口面板",
  banner: "合成数据，仅供演示",
  symbol: "标的", view: "视图", colors: "配色", metric: "敞口指标",
  summary: "关键数值", strikeChart: "行权价敞口", heatChart: "到期日热力图",
  quality: "数据质量", notes: "口径与风险",
  settings: "取数配置", settingsSymbols: "取数标的", maxExpiries: "最多读取到期日数", saveSettings: "保存配置",
  settingsLoading: "正在读取配置…", backendUnavailable: "后端不可用", configLoadError: "无法读取配置",
  symbolsHelp: (min, max) => `填写 ${min}–${max} 个不同的美股标的（如 US.SPY），用逗号或空格分隔。`,
  invalidExpiries: min => `到期日数须为不小于 ${min} 的整数。`,
  settingsTiming: "改动从下一轮取数开始生效（约 1 分钟）。",
  savingSettings: "正在保存…", savedSettings: "配置已保存。",
  saveError: status => status ? `保存失败（HTTP ${status}）。` : "保存失败，无法连接后端。",
  serverTime: "后端时间（UTC）", lastRun: "取数程序上次运行（UTC）",
  marketOpen: "常规交易时段", open: "开市", closed: "休市",
  opend: "OpenD", reachable: "可连接", unreachable: "无法连接",
  lastSuccess: "上次成功（UTC）", consecutiveFailures: "连续失败次数",
  loading: "正在读取快照…", loadError: "无法读取快照。请检查示例 JSON 和本地 HTTP 服务。",
  noData: "无数据", synthetic: "合成数据", futu_opend: "富途 / moomoo OpenD",
  delay: { unknown: "延迟未知", realtime: "实时", delayed: "延迟行情" },
  et: "美东", local: "本地", fetchWindow: "快照时段", spotTime: "现价时间",
  aggregate: count => `合计（前 ${count} 个到期日）`,
  expiry: date => `${date.expiry}${date.dte_calendar === 0 ? " · 0DTE" : ""}`,
  dte: "视图包含 0DTE。OI 是前一交易日的数。",
  palette: { standard: "绿正红负", reversed: "红正绿负" },
  spot: "现价", totalGex: "总 GEX", regime: "Regime",
  regimes: { neutral: "中性", positive: "正 Gamma", negative: "负 Gamma" },
  call: "Call Wall", put: "Put Wall", flip: "Gamma Flip", zero: "零 Gamma",
  strike: "行权价", noValue: "·", positive: "+ 正值", negative: "− 负值", flat: "0 零值",
  metricLabels: { gex: "净 GEX", split: "Call / Put 分开", dex: "DEX", vex: "VEX", cex: "CEX" },
  series: { gex_call: "Call", gex_put: "Put" },
  units: {
    gex: "美元 Delta / 标的变动 1%", split: "美元 Delta / 标的变动 1%",
    dex: "美元 Delta", vex: "美元 Delta / IV 上升 1 个百分点", cex: "美元 Delta / 日历日"
  },
  heatUnit: "各到期日净 GEX · 美元 Delta / 标的变动 1%",
  qualityFields: {
    coverage_oi: "OI 覆盖率", contracts_total: "合约总数", excluded_expired: "已到期",
    missing_oi: "缺 OI", missing_greeks: "缺 Greeks", missing_greeks_oi: "缺 Greeks 的 OI",
    missing_iv: "缺 IV", missing_delta: "缺 Delta", missing_multiplier: "缺乘数",
    stale_quotes: "过旧行情", recomputed_gamma: "补算 Gamma", recomputed_delta: "补算 Delta",
    gamma_src_vs_bs_median_rel_diff: "Gamma 相对偏差中位数"
  },
  coverageWarning: (coverage, threshold) => `OI 覆盖率 ${coverage}，低于 ${threshold} 的警告阈值。缺少 Greeks 的合约可能令敞口估计偏低。`
};

const byId = id => document.getElementById(id);
const svgNamespace = "http://www.w3.org/2000/svg";
const barRow = 20;
const heatRow = 17;
const heatGutter = 65;
const heatColumn = 51;
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("zh-CN", { style: "percent", maximumFractionDigits: 1 });
const integer = new Intl.NumberFormat("zh-CN");
const timeOptions = { dateStyle: "short", timeStyle: "medium" };
const eastern = new Intl.DateTimeFormat("zh-CN", { ...timeOptions, timeZone: "America/New_York" });
const local = new Intl.DateTimeFormat("zh-CN", timeOptions);
let snapshot;
let coverageThreshold;
let loadSequence = 0;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function svg(tag, attrs, content) {
  const node = document.createElementNS(svgNamespace, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (content !== undefined) node.textContent = content;
  return node;
}

function line(parent, x1, y1, x2, y2, className) {
  const node = svg("line", { x1, y1, x2, y2, class: className });
  parent.append(node);
  return node;
}

function signClass(value) {
  return value > 0 ? "pos" : value < 0 ? "neg" : "";
}

function money(value) {
  if (value == null) return copy.noData;
  const magnitude = Math.abs(value);
  const prefix = value > 0 ? "+" : value < 0 ? "−" : "";
  for (const [scale, suffix] of [[1e9, "B"], [1e6, "M"], [1e3, "K"]]) {
    if (magnitude >= scale) return `${prefix}$${number.format(magnitude / scale)}${suffix}`;
  }
  return `${prefix}$${number.format(magnitude)}`;
}

const price = value => value == null ? copy.noData : `$${number.format(value)}`;
const formatPercent = value => value == null ? copy.noData : percent.format(value);

function formatTime(formatter, time) {
  return time == null ? copy.noData : formatter.format(new Date(time));
}

function metadata(id, time) {
  const source = copy[snapshot.data_source] ?? copy.noData;
  const delay = copy.delay[snapshot.quote_delay] ?? copy.delay.unknown;
  const node = byId(id);
  const prefix = `${source} · ${delay}`;
  node.textContent = `${prefix} · ${copy.et} ${formatTime(eastern, time)}`;
  node.title = `${prefix} · ${copy.local} ${formatTime(local, time)}`;
  return node;
}

function metricTile(label, value, className, title) {
  const tile = element("div");
  tile.append(element("dt", label), element("dd", value, className));
  if (title) tile.title = title;
  return tile;
}

function currentView() {
  const expiry = byId("view").value;
  return expiry ? snapshot.expirations.find(view => view.expiry === expiry) : snapshot.aggregate;
}

function levels(view) {
  const result = [
    ["spot", snapshot.spot], ["call", view.call_wall],
    ["put", view.put_wall], ["flip", view.gamma_flip]
  ];
  if (view === snapshot.aggregate) result.push(["zero", view.zero_gamma]);
  return result;
}

function renderSummary(view) {
  const spotWhen = `${copy.spotTime} · ${copy.et} ${formatTime(eastern, snapshot.spot_time_utc)} · ${copy.local} ${formatTime(local, snapshot.spot_time_utc)}`;
  const spotTile = metricTile(copy.spot, price(snapshot.spot), "", spotWhen);
  const spotLabel = spotTile.querySelector("dt");
  spotLabel.textContent += ` · ${copy.et} ${formatTime(eastern, snapshot.spot_time_utc)}`;
  const regimeColor = { positive: "pos", negative: "neg" }[view.regime];
  byId("metrics").replaceChildren(
    spotTile,
    metricTile(copy.totalGex, money(view.gex_total), signClass(view.gex_total)),
    metricTile(copy.regime, copy.regimes[view.regime] ?? copy.noData, regimeColor),
    ...levels(view).slice(1).map(([key, value]) => metricTile(copy[key], price(value)))
  );
  const included = view === snapshot.aggregate
    ? snapshot.expirations.filter(expiry => view.expiries.includes(expiry.expiry))
    : [view];
  byId("dte-note").hidden = !included.some(expiry => expiry.dte_calendar === 0);
}

function chartPosition(strikes, value, rowHeight) {
  const index = strikes.findIndex(strike => strike <= value);
  if (index <= 0) return (index === 0 ? 0.5 : strikes.length - 0.5) * rowHeight;
  const upper = strikes[index - 1];
  return (index - 0.5 + (upper - value) / (upper - strikes[index])) * rowHeight;
}

function centerPlot(container, y) {
  container.scrollTop = y - container.clientHeight / 2;
}

function renderBars(view, resetScroll) {
  const panel = byId("bars");
  const metric = byId("metric").value;
  const fields = metric === "split" ? ["gex_call", "gex_put"] : [metric];
  const rows = [...view.strikes].reverse();
  const strikes = rows.map(row => row.K);
  const width = Math.max(300, panel.clientWidth);
  const height = rows.length * barRow;
  const left = 77;
  const right = width - 12;
  const zero = (left + right) / 2;
  const bound = rows.reduce((max, row) => Math.max(max, ...fields.map(field => Math.abs(row[field] ?? 0))), 0);
  const x = value => zero + value / (bound || 1) * ((right - left) / 2);
  const axis = svg("svg", { viewBox: `0 0 ${width} 20`, "aria-hidden": "true" });
  const ticks = bound ? [[left, money(-bound), "start"], [zero, "0", "middle"], [right, money(bound), "end"]]
    : [[zero, "0", "middle"]];
  axis.append(svg("text", { x: 8, y: 14, "font-size": 12 }, copy.strike));
  for (const [tick, label, align] of ticks) {
    axis.append(svg("text", { x: tick, y: 14, "font-size": 12, "text-anchor": align }, label));
  }
  byId("bar-axis").replaceChildren(axis);
  byId("bar-unit").textContent = copy.units[metric];
  byId("levels").replaceChildren(...levels(view).filter(([, value]) => value != null).map(([key]) => {
    const label = element("span", copy[key]);
    label.prepend(element("i", undefined, `mark ${key}`));
    return label;
  }));
  if (!rows.length) {
    panel.replaceChildren(element("p", copy.noData, "chart-info"));
    return;
  }

  const plot = svg("svg", { height, viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": copy.strikeChart });
  for (const [index, row] of rows.entries()) {
    const y = index * barRow;
    const detail = fields.map(field => `${copy.series[field] ?? copy.metricLabels[metric]} ${money(row[field])}`).join(" · ");
    const group = svg("g", { "data-detail": `${copy.strike} ${price(row.K)}\n${detail}` });
    group.append(svg("rect", { x: 0, y, width, height: barRow, class: index % 2 ? "band" : "", fill: "transparent" }));
    group.append(svg("text", { x: 8, y: y + 14, "font-size": 12 }, number.format(row.K)));
    for (const field of fields) {
      const value = row[field];
      if (value == null || value === 0) {
        group.append(svg("text", { x: zero + 5, y: y + 14, "font-size": 11 }, value == null ? copy.noValue : "0"));
      } else {
        const end = x(value);
        group.append(svg("rect", { x: Math.min(zero, end), y: y + 4, width: Math.abs(end - zero), height: 12, class: `bar ${signClass(value)}` }));
      }
    }
    plot.append(group);
  }
  line(plot, zero, 0, zero, height, "zero-line").setAttribute("pointer-events", "none");
  for (const [key, value] of levels(view)) {
    if (value == null) continue;
    const y = chartPosition(strikes, value, barRow);
    line(plot, left, y, right, y, `mark ${key}`).append(svg("title", {}, `${copy[key]} ${price(value)}`));
  }
  const previousScroll = panel.scrollTop;
  panel.replaceChildren(plot);
  if (resetScroll) {
    const marks = levels(view).filter(([, value]) => value != null)
      .map(([, value]) => chartPosition(strikes, value, barRow));
    const min = Math.min(...marks);
    const max = Math.max(...marks);
    const center = max - min < panel.clientHeight - 2 * barRow
      ? (min + max) / 2 : chartPosition(strikes, snapshot.spot, barRow);
    centerPlot(panel, center);
  } else {
    panel.scrollTop = previousScroll;
  }
}

function renderHeat() {
  const panel = byId("heat");
  const expirations = snapshot.expirations;
  const strikes = [...new Set(expirations.flatMap(expiry => expiry.strikes.map(row => row.K)))].sort((a, b) => b - a);
  const maps = expirations.map(expiry => new Map(expiry.strikes.map(row => [row.K, row.gex])));
  const bound = expirations.reduce((max, expiry) => expiry.strikes.reduce(
    (limit, row) => Math.max(limit, Math.abs(row.gex ?? 0)), max
  ), 0);
  const scale = byId("heat-scale");
  scale.replaceChildren(element("span", copy.heatUnit));
  const limits = element("span");
  limits.append(element("span", money(-bound), "neg"), " / ", element("span", money(bound), "pos"));
  if (bound) scale.append(limits);
  byId("heat-legend").replaceChildren(
    element("span", copy.negative, "neg"), element("span", copy.flat),
    element("span", copy.positive, "pos"), element("span", `${copy.noValue} ${copy.noData}`)
  );
  if (!strikes.length) {
    panel.replaceChildren(element("p", copy.noData, "chart-info"));
    return;
  }
  const width = heatGutter + expirations.length * heatColumn;
  const headings = element("div", undefined, "heat-heading");
  headings.style.width = `${width}px`;
  headings.style.gridTemplateColumns = `${heatGutter}px repeat(${expirations.length}, ${heatColumn}px)`;
  headings.append(element("span", copy.strike));
  for (const expiry of expirations) {
    const label = element("span", expiry.expiry.slice(5));
    label.title = copy.expiry(expiry);
    headings.append(label);
  }
  const height = strikes.length * heatRow;
  const plot = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": copy.heatChart });
  const labels = svg("g", { id: "heat-labels" });
  labels.append(svg("rect", { width: heatGutter, height, class: "heat-label-background" }));
  for (const [row, strike] of strikes.entries()) {
    const y = row * heatRow;
    labels.append(svg("text", { x: 8, y: y + 12, "font-size": 11 }, number.format(strike)));
    for (const [column, values] of maps.entries()) {
      const x = heatGutter + column * heatColumn;
      const value = values.get(strike);
      const detail = `${copy.expiry(expirations[column])} · ${copy.strike} ${price(strike)}\n${copy.metricLabels.gex} ${money(value)}`;
      const cell = svg("rect", {
        x, y, width: heatColumn - 1, height: heatRow - 1, "data-detail": detail,
        class: value ? `heat-cell ${signClass(value)}` : "heat-empty"
      });
      if (value) cell.style.setProperty("--strength", 0.11 + 0.42 * Math.sqrt(Math.abs(value) / bound));
      plot.append(cell, svg("text", {
        x: x + (heatColumn - 1) / 2, y: y + 11, "text-anchor": "middle", "font-size": 10, class: "heat-sign"
      }, value == null ? copy.noValue : value > 0 ? "+" : value < 0 ? "−" : "0"));
    }
  }
  plot.append(labels);
  const y = chartPosition(strikes, snapshot.spot, heatRow);
  line(plot, 0, y, width, y, "mark spot").setAttribute("pointer-events", "none");
  panel.replaceChildren(headings, plot);
  panel.scrollLeft = 0;
  centerPlot(panel, y);
}

function renderQuality() {
  const quality = snapshot.quality;
  byId("quality-values").replaceChildren(...Object.entries(copy.qualityFields).map(([key, label]) => {
    const value = quality[key];
    const ratio = key === "coverage_oi" || key === "gamma_src_vs_bs_median_rel_diff";
    return metricTile(label, ratio ? formatPercent(value) : value == null ? copy.noData : integer.format(value));
  }));
  const warning = byId("coverage-warning");
  warning.hidden = quality.coverage_oi == null || quality.coverage_oi >= coverageThreshold;
  warning.textContent = warning.hidden ? "" : copy.coverageWarning(
    formatPercent(quality.coverage_oi), formatPercent(coverageThreshold)
  );
}

function renderView(resetScroll) {
  const view = currentView();
  renderSummary(view);
  renderBars(view, resetScroll);
}

function setOptions(id, entries) {
  byId(id).replaceChildren(...entries.map(([value, label]) => new Option(label, value)));
}

async function fetchJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`HTTP ${response.status} ${path}`);
  return response.json();
}

function renderHealth(health, symbols = Object.keys(health.symbols ?? {})) {
  const state = (value, on, off) => value === true ? on : value === false ? off : copy.noData;
  byId("server-time").textContent = `${copy.serverTime} · ${health.server_time_utc ?? copy.noData}`;
  const fields = [
    [copy.lastRun, health.last_run_utc ?? copy.noData],
    [copy.marketOpen, state(health.market_open, copy.open, copy.closed)],
    [copy.opend, state(health.opend_reachable, copy.reachable, copy.unreachable)]
  ];
  byId("publish-health").replaceChildren(...fields.map(([label, value]) => metricTile(label, value)));
  byId("symbol-health").replaceChildren(...symbols.map(symbol => {
    const record = health.symbols?.[symbol] ?? {};
    const failures = record.consecutive_failures == null ? copy.noData : integer.format(record.consecutive_failures);
    return element("li", `${symbol} · ${copy.lastSuccess} ${record.last_success_utc ?? copy.noData} · ${copy.consecutiveFailures} ${failures}`);
  }));
}

async function startSettings() {
  const form = byId("settings-form");
  const status = byId("settings-status");
  const symbols = byId("settings-symbols");
  const expiries = byId("max-expiries");
  const save = byId("save-settings");
  let health = {};
  let healthSequence = 0;
  let current;
  let limits;
  const refreshHealth = () => renderHealth(health, current?.symbols);
  const loadHealth = async () => {
    const sequence = ++healthSequence;
    const latest = await fetchJson("/api/health").catch(() => ({}));
    if (sequence !== healthSequence) return;
    health = latest;
    refreshHealth();
  };
  status.textContent = copy.settingsLoading;
  void loadHealth();
  try {
    const response = await fetch("/api/config");
    if (!response.ok) {
      status.textContent = response.status === 500 ? copy.configLoadError : copy.backendUnavailable;
      return;
    }
    ({ config: current, limits } = await response.json());
    if (!Array.isArray(current?.symbols) || !limits?.symbols || !limits?.max_expiries) {
      throw new Error("Unexpected configuration response");
    }
  } catch {
    status.textContent = copy.backendUnavailable;
    return;
  }
  const { min_items: minItems, max_items: maxItems, pattern } = limits.symbols;
  const minExpiries = limits.max_expiries.min;
  const symbolPattern = new RegExp(`^(?:${pattern})$`);
  const help = copy.symbolsHelp(minItems, maxItems);
  const fill = config => {
    symbols.value = config.symbols.join(", ");
    expiries.value = config.max_expiries;
  };
  fill(current);
  refreshHealth();
  expiries.min = minExpiries;
  byId("symbols-help").textContent = help;
  form.hidden = false;
  status.textContent = "";
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const list = symbols.value.trim().split(/[,，\s]+/).filter(Boolean);
    if (list.length < minItems || list.length > maxItems || new Set(list).size !== list.length ||
        !list.every(symbol => symbolPattern.test(symbol))) {
      status.textContent = help;
      symbols.focus();
      return;
    }
    const count = expiries.valueAsNumber;
    if (!Number.isInteger(count) || count < minExpiries) {
      status.textContent = copy.invalidExpiries(minExpiries);
      expiries.focus();
      return;
    }
    for (const input of [symbols, expiries, save]) input.disabled = true;
    status.textContent = copy.savingSettings;
    try {
      const response = await fetch("/api/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-GEX-Request": "1" },
        body: JSON.stringify({ ...current, symbols: list, max_expiries: count })
      });
      if (response.ok) {
        current = await response.json();
        fill(current);
        refreshHealth();
        void loadHealth();
        status.textContent = copy.savedSettings;
      } else {
        status.textContent = copy.saveError(response.status);
      }
    } catch {
      status.textContent = copy.saveError();
    } finally {
      for (const input of [symbols, expiries, save]) input.disabled = false;
    }
  });
}

async function showSymbol(entry) {
  const sequence = ++loadSequence;
  byId("view").disabled = true;
  byId("dashboard").hidden = true;
  byId("snapshot-meta").textContent = "";
  byId("status").textContent = copy.loading;
  try {
    const result = await fetchJson(`data/${encodeURIComponent(entry.file)}`);
    if (sequence !== loadSequence) return;
    if (result.schema !== "gex_result_v1" || result.symbol !== entry.symbol) {
      throw new Error("Unexpected result schema or symbol");
    }
    snapshot = result;
    coverageThreshold = result.params.coverage_warn ?? entry.coverage_warn;
    byId("sample-banner").hidden = result.data_source !== "synthetic";
    setOptions("view", [
      ["", copy.aggregate(result.aggregate.expiries.length)],
      ...result.expirations.map(date => [date.expiry, copy.expiry(date)])
    ]);
    byId("view").disabled = false;
    const meta = metadata("snapshot-meta", result.fetch_finished_utc);
    meta.title += ` · ${copy.fetchWindow} ${formatTime(local, result.fetch_started_utc)} – ${formatTime(local, result.fetch_finished_utc)}`;
    for (const id of ["summary-meta", "strike-meta", "heat-meta", "quality-meta"]) {
      metadata(id, result.fetch_finished_utc);
    }
    byId("status").textContent = "";
    byId("dashboard").hidden = false;
    renderView(true);
    renderHeat();
    renderQuality();
  } catch (error) {
    if (sequence !== loadSequence) return;
    byId("dashboard").hidden = true;
    byId("view").disabled = true;
    byId("status").textContent = copy.loadError;
    console.error(error);
  }
}

function connectTooltip(panel) {
  const tooltip = byId("tooltip");
  const hide = () => { tooltip.hidden = true; };
  const show = event => {
    const cell = event.target.closest("[data-detail]");
    if (!cell) return hide();
    tooltip.textContent = cell.dataset.detail;
    tooltip.style.left = "0px";
    tooltip.style.top = "0px";
    tooltip.hidden = false;
    tooltip.style.left = `${Math.max(8, Math.min(event.clientX + 12, innerWidth - tooltip.offsetWidth - 8))}px`;
    tooltip.style.top = `${Math.max(8, Math.min(event.clientY + 12, innerHeight - tooltip.offsetHeight - 8))}px`;
  };
  panel.addEventListener("pointermove", show);
  panel.addEventListener("pointerdown", show);
  panel.addEventListener("pointerleave", hide);
  panel.addEventListener("scroll", hide, { passive: true });
}

async function start() {
  document.title = copy.title;
  for (const node of document.querySelectorAll("[data-copy]")) node.textContent = copy[node.dataset.copy];
  void startSettings();
  byId("sample-banner").textContent = copy.banner;
  byId("dte-note").textContent = copy.dte;
  setOptions("colors", Object.entries(copy.palette));
  setOptions("metric", Object.entries(copy.metricLabels));
  const applyPalette = palette => {
    const selection = Object.hasOwn(copy.palette, palette) ? palette : "standard";
    document.documentElement.dataset.palette = selection;
    byId("colors").value = selection;
  };
  try { applyPalette(localStorage.getItem("gex-palette")); }
  catch { applyPalette("standard"); }
  byId("colors").addEventListener("change", event => {
    applyPalette(event.target.value);
    try { localStorage.setItem("gex-palette", event.target.value); }
    catch (error) { console.warn(error); }
  });
  byId("view").addEventListener("change", () => renderView(true));
  byId("metric").addEventListener("change", () => renderBars(currentView(), false));
  for (const id of ["bars", "heat"]) connectTooltip(byId(id));
  byId("heat").addEventListener("scroll", event => {
    byId("heat-labels")?.setAttribute("transform", `translate(${event.currentTarget.scrollLeft} 0)`);
  }, { passive: true });
  window.addEventListener("resize", () => {
    if (!byId("dashboard").hidden) renderBars(currentView(), false);
  });
  byId("status").textContent = copy.loading;
  try {
    const index = await fetchJson("data/index.json");
    if (!index.length) throw new Error("No results in sample index");
    setOptions("symbol", index.map(entry => [entry.symbol, entry.symbol.split(".").at(-1)]));
    byId("symbol").disabled = false;
    byId("symbol").addEventListener("change", event => {
      void showSymbol(index.find(entry => entry.symbol === event.target.value));
    });
    await showSymbol(index[0]);
  } catch (error) {
    byId("status").textContent = copy.loadError;
    console.error(error);
  }
}

void start();
