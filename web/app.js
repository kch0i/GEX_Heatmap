"use strict";

const copy = {
  title: "期权敞口面板",
  banner: "合成数据，仅供演示",
  symbol: "标的", view: "视图", colors: "配色", metric: "敞口指标",
  summary: "关键数值", strikeChart: "行权价敞口", heatChart: "到期日热力图",
  quality: "数据质量", notes: "口径与风险",
  settings: "取数配置", settingsSymbols: "取数标的", maxExpiries: "最多读取到期日数",
  refreshSeconds: "刷新间隔（秒）", closeBufferMinutes: "收盘缓冲（分钟）",
  fetchPremarket: "盘前取数", fetchOvernight: "夜盘取数",
  paramR: "无风险利率 r", paramQ: "各标的股息率 q", aggregateFirstN: "合计前 N 个到期日",
  historyEveryMinutes: "历史归档间隔（分钟）", historyRetentionDays: "历史保留天数",
  historyMinFreeGb: "历史最低剩余磁盘（GB）",
  saveSettings: "保存配置",
  settingsLoading: "正在读取配置…", backendUnavailable: "后端不可用", configLoadError: "无法读取配置",
  configInvalidBanner: detail => `⚠ 当前配置文件存在校验错误，请修正后保存：${detail}`,
  fieldErrorPrefix: detail => `⚠ ${detail}`,
  reconnectBackend: "重新连接后端", reconnectingBackend: "正在重新连接后端…",
  emptyIndex: "无数据：当前尚无已发布的标的结果。",
  symbolsHelp: (min, max, def) => `范围 ${min}–${max} 个不重复美股标的（如 US.SPY），逗号或空格分隔 · 默认 ${def}`,
  rangeAndDefault: (range, def) => `${range} · 默认 ${def}`,
  rangeMinMax: (min, max) => `范围 ${min}–${max}`,
  rangeMin: min => `范围 ≥ ${min}`,
  rangeMax: max => `范围 ≤ ${max}`,
  finiteNumber: "有限数字",
  defaultBlankSpec: value => `留空用默认 ${value}`,
  defaultBool: value => `默认 ${value ? "开启" : "关闭"}`,
  qHelp: (defaultsText, range) => `${range ? `${range} · ` : ""}有默认值的标的（${defaultsText}）可留空；其他启用的标的必须填写股息率 q。`,
  qDefaultHint: value => `留空默认 ${value}`,
  qRequiredHint: "必填（无默认股息率）",
  qOptionalUnused: "未在取数标的列表中，留空将移除",
  invalidInteger: (label, range) => `${label}须为整数（${range}）。`,
  invalidNumber: (label, range) => `${label}须为有效数字（${range}）。`,
  invalidQ: (symbol, range) => `${symbol} 的股息率 q 无效（${range}）。`,
  missingQ: symbol => `${symbol} 没有默认股息率，请在 q 中填写数值。`,
  settingsTiming: info => {
    if (info.pending) {
      return `改动将在下一轮取数生效（当前生效间隔 ${info.activeSeconds} 秒，已保存新配置 ${info.configuredSeconds} 秒）。`;
    }
    if (info.rateLimited) {
      return `改动从下一轮取数开始生效（配置间隔 ${info.configuredSeconds} 秒，限频后实际间隔 ${info.effectiveSeconds} 秒）。`;
    }
    return info.activeSeconds ? `改动从下一轮取数开始生效（当前刷新间隔 ${info.activeSeconds} 秒）。` : "改动从下一轮取数开始生效。";
  },
  savingSettings: "正在保存…", savedSettings: "配置已保存。",
  saveError: (status, detail) => {
    if (!status) return "保存失败，无法连接后端。";
    return detail ? `保存失败（HTTP ${status}：${detail}）。` : `保存失败（HTTP ${status}）。`;
  },
  serverTime: "后端时间（UTC）", lastRun: "取数程序上次运行（UTC）", lastPublish: "上次成功发布（UTC）",
  lastFetch: "最后取数", roundDuration: "本轮耗时",
  refreshInterval: "刷新间隔", configuredInterval: "配置刷新间隔", effectiveInterval: "实际刷新间隔",
  intervalPending: (active, next) => `${active} 秒（已改配置为 ${next} 秒，下轮生效）`,
  intervalPendingTile: (next, previous) => `${next} 秒（待生效，上轮 ${previous} 秒）`,
  intervalEffectiveAdjusted: (configured, effective) => `${configured} 秒（实际 ${effective} 秒，限频调整）`,
  intervalWithEffective: (configured, effective) => `${configured} 秒（实际 ${effective} 秒）`,
  seconds: value => `${number.format(value)} 秒`,
  marketOpen: "常规交易时段", open: "开市", closed: "休市",
  opend: "OpenD", reachable: "可连接", unreachable: "无法连接",
  lastSuccess: "上次成功（UTC）", consecutiveFailures: "连续失败次数",
  session: "时段", spotSource: "现价来源",
  fetching: "取数时段", fetchingYes: "允许取数", fetchingNo: "未启用取数",
  sessions: {
    premarket: "盘前",
    regular: "盘中",
    extended: "盘后",
    close_buffer: "盘后",
    overnight: "夜盘",
    closed: "休市"
  },
  spotSources: {
    last_price: "最新价",
    after_price: "盘后价",
    pre_price: "盘前价",
    overnight_price: "夜盘价"
  },
  sessionTableVersion: version => `时段表版本：${version}`,
  staleBasis: { effective: "实际间隔", configured: "配置间隔" },
  staleFetchFailed: "⚠ 数据未更新：获取当前标的结果失败，当前仍显示旧快照。",
  staleMissingTime: "⚠ 数据未更新：当前快照缺少有效时间戳。",
  staleHealth: (elapsed, limit, interval, basis) =>
    `⚠ 后台未更新：取数程序已超过 ${integer.format(Math.floor(elapsed))} 秒未更新状态（阈值 ${integer.format(limit)} 秒 = 3 × ${basis} ${integer.format(interval)} 秒），当前时段与快照可能已过期。`,
  staleWarning: (elapsed, limit, interval, basis) =>
    `⚠ 数据未更新：当前标的快照已超过 ${integer.format(Math.floor(elapsed))} 秒未更新（阈值 ${integer.format(limit)} 秒 = 3 × ${basis} ${integer.format(interval)} 秒）。`,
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
const REQUEST_TIMEOUT_MS = 8000;
let snapshot;
let coverageThreshold;
let loadSequence = 0;
let indexSequence = 0;
let symbolIndex = [];
let activeEntry = null;
let healthState = {};
let healthSequence = 0;
let healthClockOffsetMs = 0;
let currentConfig = null;
let configLimits = null;
let backendAvailable = false;
let snapshotFetchFailed = false;
let configErrors = {};
let refreshTimer = null;
let staleCheckTimer = null;
let dataRefreshInFlight = false;
let healthRefreshInFlight = false;
let settingsBound = false;
let fillSettingsForm = null;
let updateSettingsTiming = null;
let activeRenderQInputs = () => {};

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

function parseUtcMs(value) {
  if (typeof value !== "string" || !value) return null;
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? ms : null;
}

function formatSession(session) {
  return typeof session === "string" && Object.hasOwn(copy.sessions, session) ? copy.sessions[session] : copy.noData;
}

function formatSpotSource(source) {
  if (typeof source !== "string" || !source) return copy.noData;
  return Object.hasOwn(copy.spotSources, source) ? copy.spotSources[source] : source;
}

function extractSessionTableVersion(health, symbol) {
  const fromSymbol = symbol ? health?.symbols?.[symbol]?.session_table_version : null;
  if (typeof fromSymbol === "string" && fromSymbol) return fromSymbol;
  if (typeof health?.session_table_version === "string" && health.session_table_version) {
    return health.session_table_version;
  }
  for (const record of Object.values(health?.symbols ?? {})) {
    if (typeof record?.session_table_version === "string" && record.session_table_version) {
      return record.session_table_version;
    }
  }
  return copy.noData;
}

function positiveNumber(value) {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

function getRefreshInfo(config = currentConfig, health = healthState, limits = configLimits) {
  const configured = positiveNumber(config?.refresh_seconds) ?? positiveNumber(limits?.refresh_seconds?.default);
  const healthConfigured = positiveNumber(health?.refresh_seconds);
  const healthEffective = positiveNumber(health?.effective_refresh_seconds);
  if (configured !== null && healthConfigured !== null && configured !== healthConfigured) {
    const active = healthEffective ?? healthConfigured;
    return {
      configuredSeconds: configured,
      healthConfiguredSeconds: healthConfigured,
      effectiveSeconds: healthEffective,
      activeSeconds: active,
      basis: healthEffective !== null ? "effective" : "configured",
      pending: true,
      rateLimited: false
    };
  }
  const baseConfigured = configured ?? healthConfigured;
  if (healthEffective !== null) {
    return {
      configuredSeconds: baseConfigured,
      healthConfiguredSeconds: healthConfigured,
      effectiveSeconds: healthEffective,
      activeSeconds: healthEffective,
      basis: "effective",
      pending: false,
      rateLimited: baseConfigured !== null && healthEffective > baseConfigured
    };
  }
  if (baseConfigured !== null) {
    return {
      configuredSeconds: baseConfigured,
      healthConfiguredSeconds: healthConfigured,
      effectiveSeconds: null,
      activeSeconds: baseConfigured,
      basis: "configured",
      pending: false,
      rateLimited: false
    };
  }
  return {
    configuredSeconds: null,
    healthConfiguredSeconds: null,
    effectiveSeconds: null,
    activeSeconds: null,
    basis: null,
    pending: false,
    rateLimited: false
  };
}

function getRefreshSeconds(config = currentConfig, health = healthState, limits = configLimits) {
  return getRefreshInfo(config, health, limits).activeSeconds;
}

function getRoundSeconds(health = healthState) {
  const value = health?.last_round_seconds ?? health?.elapsed_seconds;
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null;
}

function evaluateStale({
  nowMs,
  refreshSeconds,
  healthRefreshSeconds,
  effectiveRefreshSeconds,
  health,
  snapshot: snap,
  fetchFailed = false
}) {
  const info = getRefreshInfo(
    refreshSeconds != null ? { refresh_seconds: refreshSeconds } : null,
    {
      ...(health ?? {}),
      ...(healthRefreshSeconds !== undefined ? { refresh_seconds: healthRefreshSeconds } : {}),
      ...(effectiveRefreshSeconds !== undefined ? { effective_refresh_seconds: effectiveRefreshSeconds } : {})
    },
    null
  );
  if (fetchFailed && snap) {
    return {
      stale: true,
      reason: "fetch_failed",
      elapsedSeconds: null,
      thresholdSeconds: info.activeSeconds ? 3 * info.activeSeconds : null,
      intervalSeconds: info.activeSeconds,
      basis: info.basis
    };
  }
  const interval = info.activeSeconds;
  if (!(interval > 0)) {
    return { stale: false, reason: null, elapsedSeconds: null, thresholdSeconds: null, intervalSeconds: null, basis: info.basis };
  }
  const thresholdSeconds = 3 * interval;
  const sym = snap ? health?.symbols?.[snap.symbol] : null;
  if (snap && snap.data_source !== "synthetic" && sym?.fetching !== false) {
    // Always judge chart freshness from the rendered snapshot's own timestamp, never health's timestamps.
    const snapMs = parseUtcMs(snap.fetch_finished_utc);
    if (snapMs === null) {
      return { stale: true, reason: "missing_time", elapsedSeconds: null, thresholdSeconds, intervalSeconds: interval, basis: info.basis };
    }
    const ageSeconds = (nowMs - snapMs) / 1000;
    if (ageSeconds > thresholdSeconds) {
      return { stale: true, reason: "expired", elapsedSeconds: ageSeconds, thresholdSeconds, intervalSeconds: interval, basis: info.basis };
    }
  }
  // Independently check publisher heartbeat so a stopped publisher during closed/fetching=false still alerts.
  const lastRunMs = parseUtcMs(health?.last_run_utc);
  if (lastRunMs !== null) {
    const runAge = (nowMs - lastRunMs) / 1000;
    if (runAge > thresholdSeconds) {
      return { stale: true, reason: "health_stale", elapsedSeconds: runAge, thresholdSeconds, intervalSeconds: interval, basis: info.basis };
    }
  }
  return { stale: false, reason: null, elapsedSeconds: null, thresholdSeconds, intervalSeconds: interval, basis: info.basis };
}

function currentNowMs() {
  return Date.now() + healthClockOffsetMs;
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
  const symHealth = healthState?.symbols?.[snapshot.symbol] ?? {};
  const sessionText = formatSession(symHealth.session);
  const spotSourceText = formatSpotSource(symHealth.spot_source);
  const spotWhen = `${copy.spotTime} · ${copy.et} ${formatTime(eastern, snapshot.spot_time_utc)} · ${copy.local} ${formatTime(local, snapshot.spot_time_utc)} · ${copy.session} ${sessionText} · ${copy.spotSource} ${spotSourceText}`;
  const spotTile = element("div", undefined, "spot-tile");
  spotTile.title = spotWhen;
  const spotLabel = element("dt");
  spotLabel.append(
    document.createTextNode(`${copy.spot} · ${copy.et} ${formatTime(eastern, snapshot.spot_time_utc)} `),
    element("span", sessionText, "session-badge"),
    document.createTextNode(` · ${copy.spotSource} ${spotSourceText}`)
  );
  spotTile.append(spotLabel, element("dd", price(snapshot.spot)));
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

function renderHeat(resetScroll = true) {
  const panel = byId("heat");
  const previousScrollTop = panel.scrollTop;
  const previousScrollLeft = panel.scrollLeft;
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
  if (resetScroll) {
    panel.scrollLeft = 0;
    centerPlot(panel, y);
  } else {
    panel.scrollTop = previousScrollTop;
    panel.scrollLeft = previousScrollLeft;
    byId("heat-labels")?.setAttribute("transform", `translate(${panel.scrollLeft} 0)`);
  }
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

async function fetchJson(path, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const response = await fetch(path, controller ? { ...options, signal: controller.signal } : options);
    if (!response.ok) throw new Error(`HTTP ${response.status} ${path}`);
    return await response.json();
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
}

async function fetchResponseJson(path, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  let timedOut = false;
  const timer = controller ? setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs) : null;
  try {
    const response = await fetch(path, controller ? { ...options, signal: controller.signal } : options);
    let body = null;
    try {
      body = await response.json();
    } catch (error) {
      if (timedOut || error?.name === "AbortError" || response.ok) throw error;
      body = null;
    }
    return { ok: response.ok, status: response.status, body };
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
}

function formatIntervalSummary(info) {
  if (info.pending) {
    return copy.intervalPending(number.format(info.activeSeconds), number.format(info.configuredSeconds));
  }
  if (info.rateLimited) {
    return copy.intervalEffectiveAdjusted(number.format(info.configuredSeconds), number.format(info.effectiveSeconds));
  }
  if (info.effectiveSeconds !== null && info.configuredSeconds !== null) {
    return copy.intervalWithEffective(number.format(info.configuredSeconds), number.format(info.effectiveSeconds));
  }
  if (info.activeSeconds !== null) return copy.seconds(info.activeSeconds);
  return copy.noData;
}

function renderFreshness() {
  const snapTime = snapshot?.fetch_finished_utc ?? null;
  const roundSec = getRoundSeconds();
  const info = getRefreshInfo();
  const freshness = byId("freshness-meta");
  const snapTimeEt = snapTime ? `${copy.et} ${formatTime(eastern, snapTime)}` : copy.noData;
  const roundText = roundSec != null ? copy.seconds(roundSec) : copy.noData;
  const intervalText = formatIntervalSummary(info);
  freshness.textContent = `${copy.lastFetch} ${snapTimeEt} · ${copy.roundDuration} ${roundText} · ${copy.refreshInterval} ${intervalText}`;
  freshness.title = snapTime
    ? `${snapshot.symbol} · ${copy.local} ${formatTime(local, snapTime)} · UTC ${snapTime}`
    : copy.noData;

  const warning = byId("stale-warning");
  const status = evaluateStale({
    nowMs: currentNowMs(),
    refreshSeconds: info.configuredSeconds,
    healthRefreshSeconds: info.healthConfiguredSeconds,
    effectiveRefreshSeconds: info.effectiveSeconds,
    health: healthState,
    snapshot,
    fetchFailed: snapshotFetchFailed
  });
  warning.hidden = !status.stale;
  if (!status.stale) {
    warning.textContent = "";
  } else if (status.reason === "fetch_failed") {
    warning.textContent = copy.staleFetchFailed;
  } else if (status.reason === "missing_time") {
    warning.textContent = copy.staleMissingTime;
  } else if (status.reason === "health_stale") {
    warning.textContent = copy.staleHealth(
      status.elapsedSeconds,
      status.thresholdSeconds,
      status.intervalSeconds,
      copy.staleBasis[status.basis] ?? copy.refreshInterval
    );
  } else {
    warning.textContent = copy.staleWarning(
      status.elapsedSeconds,
      status.thresholdSeconds,
      status.intervalSeconds,
      copy.staleBasis[status.basis] ?? copy.refreshInterval
    );
  }

  const versionNode = byId("session-table-version");
  versionNode.textContent = copy.sessionTableVersion(extractSessionTableVersion(healthState, snapshot?.symbol));
  if (updateSettingsTiming) updateSettingsTiming();
}

function renderHealth(health, symbols = Object.keys(health.symbols ?? {})) {
  const state = (value, on, off) => value === true ? on : value === false ? off : copy.noData;
  const roundSec = getRoundSeconds(health);
  const info = getRefreshInfo(currentConfig, health, configLimits);
  const symbolList = Array.isArray(symbols) ? symbols : Object.keys(health.symbols ?? {});
  const configuredDisplay = info.pending
    ? copy.intervalPendingTile(number.format(info.configuredSeconds), number.format(info.healthConfiguredSeconds))
    : (info.configuredSeconds !== null ? copy.seconds(info.configuredSeconds) : copy.noData);
  const effectiveDisplay = info.effectiveSeconds !== null ? copy.seconds(info.effectiveSeconds) : copy.noData;
  byId("server-time").textContent = `${copy.serverTime} · ${health.server_time_utc ?? copy.noData}`;
  const fields = [
    [copy.lastRun, health.last_run_utc ?? copy.noData],
    [copy.lastPublish, health.last_publish_utc ?? copy.noData],
    [copy.roundDuration, roundSec != null ? copy.seconds(roundSec) : copy.noData],
    [copy.configuredInterval, configuredDisplay],
    [copy.effectiveInterval, effectiveDisplay],
    [copy.marketOpen, state(health.market_open, copy.open, copy.closed)],
    [copy.opend, state(health.opend_reachable, copy.reachable, copy.unreachable)]
  ];
  byId("publish-health").replaceChildren(...fields.map(([label, value]) => metricTile(label, value)));
  byId("symbol-health").replaceChildren(...symbolList.map(symbol => {
    const record = health.symbols?.[symbol] ?? {};
    const failures = record.consecutive_failures == null ? copy.noData : integer.format(record.consecutive_failures);
    return element(
      "li",
      `${symbol} · ${copy.session} ${formatSession(record.session)} · ${copy.fetching} ${state(record.fetching, copy.fetchingYes, copy.fetchingNo)} · ${copy.spotSource} ${formatSpotSource(record.spot_source)} · ${copy.lastSuccess} ${record.last_success_utc ?? copy.noData} · ${copy.consecutiveFailures} ${failures}`
    );
  }));
  renderFreshness();
  if (snapshot && !byId("dashboard").hidden) renderSummary(currentView());
}

function clearDisplayedSymbols() {
  // Invalidate any in-flight symbol fetches so removed symbols cannot redraw after clearing.
  ++loadSequence;
  symbolIndex = [];
  activeEntry = null;
  snapshot = null;
  snapshotFetchFailed = false;
  setOptions("symbol", []);
  byId("symbol").disabled = true;
  setOptions("view", []);
  byId("view").disabled = true;
  byId("dashboard").hidden = true;
  byId("sample-banner").hidden = true;
  byId("snapshot-meta").textContent = "";
  byId("status").textContent = copy.emptyIndex;
  renderFreshness();
}

function setBackendUnavailableUI(message = copy.backendUnavailable) {
  backendAvailable = false;
  byId("settings-status").textContent = message;
  const btn = byId("reconnect-backend");
  btn.hidden = false;
  btn.disabled = false;
}

async function refreshHealthState({ stopOnError = false } = {}) {
  if (healthRefreshInFlight) return backendAvailable;
  healthRefreshInFlight = true;
  const sequence = ++healthSequence;
  try {
    const latest = await fetchJson("/api/health", { cache: "no-store" });
    if (sequence !== healthSequence) return true;
    healthState = latest;
    const serverMs = parseUtcMs(latest.server_time_utc);
    if (serverMs !== null) healthClockOffsetMs = serverMs - Date.now();
    renderHealth(healthState, currentConfig?.symbols);
    return true;
  } catch {
    if (sequence !== healthSequence) return false;
    if (stopOnError) setBackendUnavailableUI(copy.backendUnavailable);
    renderHealth(healthState, currentConfig?.symbols);
    return false;
  } finally {
    healthRefreshInFlight = false;
  }
}

function clearRefreshTimer() {
  if (refreshTimer !== null) {
    clearTimeout(refreshTimer);
    refreshTimer = null;
  }
}

function clearStaleCheckTimer() {
  if (staleCheckTimer !== null) {
    clearInterval(staleCheckTimer);
    staleCheckTimer = null;
  }
}

function startStaleCheckTimer() {
  clearStaleCheckTimer();
  if (document.hidden || document.visibilityState === "hidden") return;
  staleCheckTimer = setInterval(() => {
    if (!document.hidden) renderFreshness();
  }, 5000);
}

function scheduleRefresh() {
  clearRefreshTimer();
  if (document.hidden || document.visibilityState === "hidden") return;
  const seconds = getRefreshSeconds();
  if (!seconds) return;
  if (!backendAvailable && (!snapshot || snapshot.data_source === "synthetic")) return;
  refreshTimer = setTimeout(() => {
    refreshTimer = null;
    void runAutoRefresh();
  }, seconds * 1000);
}

async function refreshDataRound() {
  if (document.hidden || document.visibilityState === "hidden") return;
  if (!backendAvailable && snapshot?.data_source === "synthetic") return;
  const idxSeq = ++indexSequence;
  let target = activeEntry;
  let forceFullRender = false;
  try {
    const index = await fetchJson("data/index.json", { cache: "no-store" });
    if (idxSeq !== indexSequence) return;
    if (!Array.isArray(index)) throw new Error("Expected array in data/index.json");
    if (index.length === 0) {
      clearDisplayedSymbols();
      return;
    }
    symbolIndex = index;
    const selected = byId("symbol").value || activeEntry?.symbol || "";
    setOptions("symbol", index.map(entry => [entry.symbol, entry.symbol.split(".").at(-1)]));
    byId("symbol").disabled = false;
    const match = index.find(entry => entry.symbol === selected) ?? index[0];
    byId("symbol").value = match.symbol;
    forceFullRender = byId("dashboard").hidden || !activeEntry || activeEntry.symbol !== match.symbol;
    target = match;
  } catch (error) {
    if (idxSeq !== indexSequence) return;
    // Keep currently rendered dashboard and symbol selection on transient index read errors.
    console.warn(error);
  }
  if (idxSeq !== indexSequence || document.hidden || document.visibilityState === "hidden") return;
  if (target) {
    await showSymbol(target, { background: !forceFullRender });
  }
}

async function runAutoRefresh() {
  if (dataRefreshInFlight || document.hidden || document.visibilityState === "hidden") return;
  dataRefreshInFlight = true;
  if (backendAvailable) {
    // Run health independently with its own in-flight guard and timeout so slow health never stalls chart refreshes.
    void refreshHealthState({ stopOnError: true });
  }
  try {
    await refreshDataRound();
  } finally {
    dataRefreshInFlight = false;
    renderFreshness();
    scheduleRefresh();
  }
}

function formatRangeText(spec) {
  if (!spec) return copy.finiteNumber;
  if (spec.min != null && spec.max != null) return copy.rangeMinMax(spec.min, spec.max);
  if (spec.min != null) return copy.rangeMin(spec.min);
  if (spec.max != null) return copy.rangeMax(spec.max);
  return copy.finiteNumber;
}

function parseSymbolList(text) {
  return text.trim().split(/[,，\s]+/).filter(Boolean);
}

function inRange(value, spec) {
  if (!Number.isFinite(value)) return false;
  if (spec?.min != null && value < spec.min) return false;
  if (spec?.max != null && value > spec.max) return false;
  return true;
}

function renderConfigFieldErrors(errors) {
  const form = byId("settings-form");
  for (const node of form.querySelectorAll(".field-error")) node.remove();
  const entries = Object.entries(errors ?? {});
  if (!entries.length) return;
  for (const [key, message] of entries) {
    const hint = byId(`hint-${key}`);
    if (hint?.parentElement) {
      hint.insertAdjacentElement("afterend", element("small", copy.fieldErrorPrefix(message), "field-error"));
    }
  }
}

async function loadBackendConfig() {
  const form = byId("settings-form");
  const status = byId("settings-status");
  const reconnectBtn = byId("reconnect-backend");
  const symbolsInput = byId("settings-symbols");
  const save = byId("save-settings");
  const numericFields = [
    { key: "max_expiries", id: "max-expiries", label: copy.maxExpiries, integer: true },
    { key: "refresh_seconds", id: "refresh-seconds", label: copy.refreshSeconds, integer: true },
    { key: "close_buffer_minutes", id: "close-buffer-minutes", label: copy.closeBufferMinutes, integer: true },
    { key: "aggregate_first_n", id: "aggregate-first-n", label: copy.aggregateFirstN, integer: true },
    { key: "history_every_minutes", id: "history-every-minutes", label: copy.historyEveryMinutes, integer: true },
    { key: "history_retention_days", id: "history-retention-days", label: copy.historyRetentionDays, integer: true },
    { key: "history_min_free_gb", id: "history-min-free-gb", label: copy.historyMinFreeGb, integer: false }
  ];
  const toggleFields = [
    { key: "fetch_premarket", id: "fetch-premarket" },
    { key: "fetch_overnight", id: "fetch-overnight" }
  ];
  const rInput = byId("param-r");
  const qList = byId("param-q-list");
  let qDraft = {};

  reconnectBtn.disabled = true;
  status.textContent = settingsBound ? copy.reconnectingBackend : copy.settingsLoading;
  try {
    const [configResult] = await Promise.all([
      fetchResponseJson("/api/config", { cache: "no-store" }),
      refreshHealthState()
    ]);
    if (!configResult.ok) {
      setBackendUnavailableUI(configResult.status === 500 ? copy.configLoadError : copy.backendUnavailable);
      return;
    }
    const payload = configResult.body;
    if (!payload?.config || typeof payload.config !== "object" || !payload?.limits?.symbols || !payload?.limits?.max_expiries) {
      throw new Error("Unexpected configuration response");
    }
    currentConfig = payload.config;
    configLimits = payload.limits;
    configErrors = payload.errors && typeof payload.errors === "object" ? payload.errors : {};
    backendAvailable = true;
    reconnectBtn.hidden = true;
  } catch {
    setBackendUnavailableUI(copy.backendUnavailable);
    return;
  }

  const limits = configLimits;
  const { min_items: minItems, max_items: maxItems, pattern, default: defaultSymbols } = limits.symbols;
  const symbolPattern = new RegExp(`^(?:${pattern})$`);
  const qKeyPattern = new RegExp(`^(?:${limits.q?.key_pattern ?? pattern})$`);
  const symbolsHelp = copy.symbolsHelp(minItems, maxItems, (defaultSymbols ?? ["US.SPY", "US.QQQ"]).join(", "));
  byId("hint-symbols").textContent = symbolsHelp;

  for (const field of numericFields) {
    const spec = limits[field.key] ?? {};
    const input = byId(field.id);
    if (spec.min != null) input.min = spec.min;
    if (spec.max != null) input.max = spec.max;
    byId(`hint-${field.key}`).textContent = copy.rangeAndDefault(formatRangeText(spec), spec.default ?? copy.noData);
  }
  for (const field of toggleFields) {
    const spec = limits[field.key] ?? {};
    byId(`hint-${field.key}`).textContent = copy.defaultBool(Boolean(spec.default));
  }
  const rSpec = limits.r ?? {};
  if (rSpec.min != null) rInput.min = rSpec.min;
  if (rSpec.max != null) rInput.max = rSpec.max;
  byId("hint-r").textContent = `${formatRangeText(rSpec)} · ${copy.defaultBlankSpec(rSpec.spec_default ?? copy.noData)}`;
  const qSpec = limits.q ?? {};
  const specDefaults = qSpec.spec_defaults ?? {};
  const qDefaultsText = Object.entries(specDefaults)
    .map(([sym, value]) => `${sym} ${value}`).join("、") || copy.noData;
  const qRangeText = qSpec.min != null || qSpec.max != null ? formatRangeText(qSpec) : "";
  byId("hint-q").textContent = copy.qHelp(qDefaultsText, qRangeText);

  const renderQInputs = () => {
    const validSymbols = parseSymbolList(symbolsInput.value).filter(sym => symbolPattern.test(sym));
    const activeSet = new Set(validSymbols);
    const ordered = [...new Set([...validSymbols, ...Object.keys(qDraft)])];
    qList.replaceChildren(...ordered.map(sym => {
      const hasDefault = Object.hasOwn(specDefaults, sym);
      const isRequired = activeSet.has(sym) && !hasDefault;
      const label = element("label");
      const title = element("span", sym);
      if (isRequired) title.append(element("span", "*", "required-mark"));
      const input = element("input");
      input.type = "number";
      input.step = "any";
      input.dataset.qSymbol = sym;
      input.required = isRequired;
      if (qSpec.min != null) input.min = qSpec.min;
      if (qSpec.max != null) input.max = qSpec.max;
      input.value = qDraft[sym] ?? "";
      input.addEventListener("input", () => {
        qDraft[sym] = input.value;
      });
      const hintText = hasDefault
        ? copy.qDefaultHint(specDefaults[sym])
        : (isRequired ? copy.qRequiredHint : copy.qOptionalUnused);
      const hint = element("small", hintText, "field-hint");
      label.append(title, input, hint);
      return label;
    }));
  };
  activeRenderQInputs = renderQInputs;

  updateSettingsTiming = () => {
    byId("settings-timing").textContent = copy.settingsTiming(getRefreshInfo());
  };

  fillSettingsForm = config => {
    const rawSymbols = config.symbols;
    symbolsInput.value = Array.isArray(rawSymbols)
      ? rawSymbols.join(", ")
      : (rawSymbols == null ? (defaultSymbols ?? []).join(", ") : String(rawSymbols));
    for (const field of numericFields) {
      const hasRaw = config[field.key] != null;
      const value = hasRaw
        ? config[field.key]
        : (Object.hasOwn(configErrors, field.key) ? "" : limits[field.key]?.default);
      byId(field.id).value = value ?? "";
    }
    for (const field of toggleFields) {
      const value = config[field.key] ?? limits[field.key]?.default;
      byId(field.id).checked = Boolean(value);
    }
    const rValue = config.r;
    rInput.value = rValue == null ? "" : String(rValue);
    qDraft = {};
    if (config.q && typeof config.q === "object" && !Array.isArray(config.q)) {
      for (const [sym, value] of Object.entries(config.q)) {
        if (value != null) qDraft[sym] = String(value);
      }
    }
    renderQInputs();
    updateSettingsTiming();
  };

  fillSettingsForm(currentConfig);
  renderConfigFieldErrors(configErrors);
  renderHealth(healthState, currentConfig.symbols);
  form.hidden = false;
  const errorMessages = Object.values(configErrors);
  status.textContent = errorMessages.length ? copy.configInvalidBanner(errorMessages.join("；")) : "";
  scheduleRefresh();

  if (settingsBound) return;
  settingsBound = true;
  symbolsInput.addEventListener("input", () => activeRenderQInputs());

  const setFormDisabled = disabled => {
    for (const control of form.querySelectorAll("input, button")) control.disabled = disabled;
  };

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const list = parseSymbolList(symbolsInput.value);
    if (list.length < minItems || list.length > maxItems || new Set(list).size !== list.length ||
        !list.every(symbol => symbolPattern.test(symbol))) {
      status.textContent = symbolsHelp;
      symbolsInput.focus();
      return;
    }

    // Build only known schema keys so unknown legacy keys on disk are never re-submitted.
    const next = { symbols: list };
    for (const field of numericFields) {
      const input = byId(field.id);
      const spec = configLimits[field.key] ?? {};
      const value = input.valueAsNumber;
      const valid = (field.integer ? Number.isInteger(value) : Number.isFinite(value)) && inRange(value, spec);
      if (!valid) {
        const range = formatRangeText(spec);
        status.textContent = field.integer ? copy.invalidInteger(field.label, range) : copy.invalidNumber(field.label, range);
        input.focus();
        return;
      }
      next[field.key] = value;
    }
    for (const field of toggleFields) {
      next[field.key] = byId(field.id).checked;
    }
    const rRaw = rInput.value.trim();
    if (rRaw === "") {
      next.r = null;
    } else {
      const rNum = Number(rRaw);
      if (!inRange(rNum, configLimits.r ?? {})) {
        status.textContent = copy.invalidNumber(copy.paramR, formatRangeText(configLimits.r ?? {}));
        rInput.focus();
        return;
      }
      next.r = rNum;
    }

    const nextQ = {};
    const qInputsBySymbol = new Map();
    for (const input of qList.querySelectorAll("input[data-q-symbol]")) {
      const sym = input.dataset.qSymbol;
      qInputsBySymbol.set(sym, input);
      const raw = input.value.trim();
      if (raw === "") continue;
      const qNum = Number(raw);
      if (!qKeyPattern.test(sym) || !inRange(qNum, configLimits.q ?? {})) {
        status.textContent = copy.invalidQ(sym, formatRangeText(configLimits.q ?? {}));
        input.focus();
        return;
      }
      nextQ[sym] = qNum;
    }
    const currentSpecDefaults = configLimits.q?.spec_defaults ?? {};
    for (const sym of list) {
      if (!Object.hasOwn(currentSpecDefaults, sym) && !Object.hasOwn(nextQ, sym)) {
        status.textContent = copy.missingQ(sym);
        qInputsBySymbol.get(sym)?.focus();
        return;
      }
    }
    next.q = nextQ;

    setFormDisabled(true);
    status.textContent = copy.savingSettings;
    try {
      const result = await fetchResponseJson("/api/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-GEX-Request": "1" },
        body: JSON.stringify(next)
      });
      if (result.ok) {
        if (!result.body || typeof result.body !== "object" || Array.isArray(result.body)) {
          throw new Error("Unexpected configuration save response");
        }
        backendAvailable = true;
        reconnectBtn.hidden = true;
        currentConfig = result.body;
        configErrors = {};
        renderConfigFieldErrors(configErrors);
        fillSettingsForm(currentConfig);
        renderHealth(healthState, currentConfig.symbols);
        void refreshHealthState();
        void refreshDataRound();
        scheduleRefresh();
        status.textContent = copy.savedSettings;
      } else {
        const detail = typeof result.body?.error === "string" ? result.body.error : "";
        status.textContent = copy.saveError(result.status, detail);
      }
    } catch {
      status.textContent = copy.saveError();
    } finally {
      setFormDisabled(false);
      save.disabled = false;
    }
  });
}

async function startSettings() {
  byId("reconnect-backend").addEventListener("click", () => {
    void loadBackendConfig();
  });
  await loadBackendConfig();
}

async function showSymbol(entry, { background = false } = {}) {
  if (!entry) return;
  activeEntry = entry;
  const sequence = ++loadSequence;
  if (!background) {
    byId("view").disabled = true;
    byId("dashboard").hidden = true;
    byId("snapshot-meta").textContent = "";
    byId("status").textContent = copy.loading;
  }
  try {
    const result = await fetchJson(`data/${encodeURIComponent(entry.file)}`, { cache: "no-store" });
    if (sequence !== loadSequence) return;
    if (result.schema !== "gex_result_v1" || result.symbol !== entry.symbol) {
      throw new Error("Unexpected result schema or symbol");
    }
    const previousView = background ? byId("view").value : "";
    snapshot = result;
    snapshotFetchFailed = false;
    coverageThreshold = result.params.coverage_warn ?? entry.coverage_warn;
    byId("sample-banner").hidden = result.data_source !== "synthetic";
    setOptions("view", [
      ["", copy.aggregate(result.aggregate.expiries.length)],
      ...result.expirations.map(date => [date.expiry, copy.expiry(date)])
    ]);
    if (background && previousView && result.expirations.some(date => date.expiry === previousView)) {
      byId("view").value = previousView;
    }
    byId("view").disabled = false;
    const meta = metadata("snapshot-meta", result.fetch_finished_utc);
    meta.title += ` · ${copy.fetchWindow} ${formatTime(local, result.fetch_started_utc)} – ${formatTime(local, result.fetch_finished_utc)}`;
    for (const id of ["summary-meta", "strike-meta", "heat-meta", "quality-meta"]) {
      metadata(id, result.fetch_finished_utc);
    }
    byId("status").textContent = "";
    byId("dashboard").hidden = false;
    renderView(!background);
    renderHeat(!background);
    renderQuality();
    renderFreshness();
  } catch (error) {
    if (sequence !== loadSequence) return;
    if (background) {
      snapshotFetchFailed = true;
      renderFreshness();
    } else {
      snapshot = null;
      snapshotFetchFailed = false;
      byId("dashboard").hidden = true;
      byId("view").disabled = true;
      byId("status").textContent = copy.loadError;
      renderFreshness();
    }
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
  renderFreshness();
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || document.visibilityState === "hidden") {
      clearRefreshTimer();
      clearStaleCheckTimer();
    } else {
      startStaleCheckTimer();
      clearRefreshTimer();
      void runAutoRefresh();
    }
  });
  startStaleCheckTimer();
  byId("symbol").addEventListener("change", event => {
    void showSymbol(symbolIndex.find(entry => entry.symbol === event.target.value));
  });
  const initialIdxSeq = ++indexSequence;
  try {
    const index = await fetchJson("data/index.json", { cache: "no-store" });
    if (initialIdxSeq !== indexSequence) return;
    if (!Array.isArray(index)) throw new Error("Expected array in data/index.json");
    if (!index.length) {
      clearDisplayedSymbols();
    } else {
      symbolIndex = index;
      setOptions("symbol", index.map(entry => [entry.symbol, entry.symbol.split(".").at(-1)]));
      byId("symbol").disabled = false;
      await showSymbol(index[0]);
    }
  } catch (error) {
    if (initialIdxSeq !== indexSequence) return;
    byId("status").textContent = copy.loadError;
    console.error(error);
  } finally {
    scheduleRefresh();
  }
}

if (typeof document !== "undefined") void start();
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    copy,
    formatSession,
    formatSpotSource,
    extractSessionTableVersion,
    evaluateStale,
    fetchResponseJson,
    getRefreshInfo,
    getRefreshSeconds,
    getRoundSeconds,
    formatIntervalSummary,
    formatRangeText,
    parseSymbolList
  };
}
