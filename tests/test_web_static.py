"""Check required disclosures and local-only web resources."""

import json
import re
import shutil
import subprocess
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def test_visible_disclosures():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    notes = re.search(r'<ul id="method-notes">(.*?)</ul>', html, re.S)
    assert notes is not None
    items = re.findall(r"<li>(.*?)</li>", notes[1], re.S)
    required_terms = [
        ("估算", "真实持仓", "Gamma Flip", "Call / Put Wall"),
        ("做市商", "假设", "Put", "Call", "反转"),
        ("未平仓量每天更新一次", "盘中", "0DTE"),
        ("券商账户", "数据时间", "延迟"),
        ("宏观事件", "流动性冲击", "失效"),
        ("计算和展示", "投资建议", "交易信号", "下单", "期权风险"),
    ]
    assert len(items) == len(required_terms)
    for item, terms in zip(items, required_terms):
        assert all(term in item for term in terms), item


def test_static_files_use_local_resources_and_neutral_copy():
    for name in ("index.html", "app.js", "style.css"):
        source = (WEB / name).read_text(encoding="utf-8")
        assert all(word not in source for word in ("买入", "卖出", "推荐")), name
        source = source.replace('"http://www.w3.org/2000/svg"', '"SVG namespace"')
        assert not re.search(r"https?://|(?:[=\"'(]\s*)//[\w.-]", source), name


def test_web_full_settings_safe_dom_and_refresh_pause():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    js = (WEB / "app.js").read_text(encoding="utf-8")

    # Never inject dynamic content with HTML string concatenation.
    assert not re.search(r"\b(?:innerHTML|outerHTML|insertAdjacentHTML)\b", js)

    # All 12 config controls + freshness/session display elements exist.
    required_ids = [
        "settings-symbols", "max-expiries", "refresh-seconds", "close-buffer-minutes",
        "fetch-premarket", "fetch-overnight", "param-r", "param-q-list", "aggregate-first-n",
        "history-every-minutes", "history-retention-days", "history-min-free-gb",
        "freshness-meta", "stale-warning", "session-table-version", "reconnect-backend",
    ]
    for element_id in required_ids:
        assert f'id="{element_id}"' in html, element_id

    # Auto-refresh pauses on hidden tab, uses timeout/decoupled health, and tracks T14 fields.
    assert "visibilitychange" in js
    assert "document.hidden" in js
    assert "clearRefreshTimer" in js
    assert "X-GEX-Request" in js
    assert "AbortController" in js
    assert "fetchResponseJson" in js
    assert "dataRefreshInFlight" in js
    assert "healthRefreshInFlight" in js
    assert "clearDisplayedSymbols" in js
    assert "++loadSequence" in js
    assert "indexSequence" in js
    assert "snapshotFetchFailed" in js
    assert "staleHealth" in js and "后台未更新" in js
    assert "last_publish_utc" in js
    assert "effective_refresh_seconds" in js
    assert "允许取数" in js and "未启用取数" in js


def test_web_js_session_and_stale_helpers():
    node = shutil.which("node")
    if node is None:
        return
    script = r"""
const assert = require("assert");
const app = require(process.argv[1]);

assert.strictEqual(app.formatSession("premarket"), "盘前");
assert.strictEqual(app.formatSession("regular"), "盘中");
assert.strictEqual(app.formatSession("extended"), "盘后");
assert.strictEqual(app.formatSession("close_buffer"), "盘后");
assert.strictEqual(app.formatSession("overnight"), "夜盘");
assert.strictEqual(app.formatSession("closed"), "休市");
assert.strictEqual(app.formatSession(undefined), "无数据");
assert.strictEqual(app.formatSession(null), "无数据");

assert.strictEqual(app.formatSpotSource("last_price"), "最新价");
assert.strictEqual(app.formatSpotSource("after_price"), "盘后价");
assert.strictEqual(app.formatSpotSource("pre_price"), "盘前价");
assert.strictEqual(app.formatSpotSource("overnight_price"), "夜盘价");
assert.strictEqual(app.formatSpotSource(undefined), "无数据");

assert.strictEqual(
  app.extractSessionTableVersion({ symbols: { "US.SPY": { session_table_version: "2026-12-09" } } }, "US.SPY"),
  "2026-12-09"
);
assert.strictEqual(app.extractSessionTableVersion({}, "US.SPY"), "无数据");

const baseMs = Date.parse("2026-12-09T20:00:00Z");
const fresh = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 30,
  healthRefreshSeconds: 30,
  effectiveRefreshSeconds: 30,
  health: {
    last_run_utc: "2026-12-09T19:59:00Z",
    symbols: { "US.SPY": { fetching: true, last_success_utc: "2026-12-09T19:59:00Z" } }
  },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T19:59:00Z" }
});
assert.strictEqual(fresh.stale, false);

// Health being fresh must NOT hide a stale rendered snapshot!
const staleSnapshotFreshHealth = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 15,
  healthRefreshSeconds: 15,
  effectiveRefreshSeconds: 15,
  health: {
    last_run_utc: "2026-12-09T19:59:58Z",
    symbols: { "US.SPY": { fetching: true, last_success_utc: "2026-12-09T19:59:58Z" } }
  },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T19:57:00Z" }
});
assert.strictEqual(staleSnapshotFreshHealth.stale, true);
assert.strictEqual(staleSnapshotFreshHealth.reason, "expired");
assert.strictEqual(staleSnapshotFreshHealth.thresholdSeconds, 45);

// Result fetch failure must immediately flag stale even if existing snapshot is recent.
const fetchFailure = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 30,
  health: {},
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T19:59:55Z" },
  fetchFailed: true
});
assert.strictEqual(fetchFailure.stale, true);
assert.strictEqual(fetchFailure.reason, "fetch_failed");

const closedSession = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 30,
  health: {
    last_run_utc: "2026-12-09T19:59:50Z",
    symbols: { "US.SPY": { fetching: false } }
  },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T10:00:00Z" }
});
assert.strictEqual(closedSession.stale, false);

// Frozen closed health (publisher stopped) must trigger health_stale ("后台未更新")!
const frozenClosedHealth = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 30,
  health: {
    last_run_utc: "2026-12-09T18:00:00Z",
    symbols: { "US.SPY": { fetching: false } }
  },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T10:00:00Z" }
});
assert.strictEqual(frozenClosedHealth.stale, true);
assert.strictEqual(frozenClosedHealth.reason, "health_stale");
assert.strictEqual(frozenClosedHealth.thresholdSeconds, 90);
assert(app.copy.staleHealth(7200, 90, 30, "配置间隔").includes("后台未更新"));

const noInterval = app.evaluateStale({ nowMs: baseMs, refreshSeconds: null, health: {}, snapshot: null });
assert.strictEqual(noInterval.stale, false);

// Rate-limited effective interval matching configured refresh_seconds.
const effectiveFresh = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 15,
  healthRefreshSeconds: 15,
  effectiveRefreshSeconds: 34,
  health: { symbols: { "US.SPY": { fetching: true } } },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T19:58:40Z" }
});
assert.strictEqual(effectiveFresh.stale, false);
assert.strictEqual(effectiveFresh.thresholdSeconds, 102);
assert.strictEqual(effectiveFresh.basis, "effective");

const effectiveStale = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 15,
  healthRefreshSeconds: 15,
  effectiveRefreshSeconds: 34,
  health: { symbols: { "US.SPY": { fetching: true } } },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T19:58:10Z" }
});
assert.strictEqual(effectiveStale.stale, true);
assert.strictEqual(effectiveStale.thresholdSeconds, 102);
assert.strictEqual(effectiveStale.basis, "effective");

const rateLimitedInfo = app.getRefreshInfo(
  { refresh_seconds: 15 },
  { refresh_seconds: 15, effective_refresh_seconds: 34 },
  null
);
assert.strictEqual(rateLimitedInfo.pending, false);
assert.strictEqual(rateLimitedInfo.rateLimited, true);
const rateLimitedText = app.formatIntervalSummary(rateLimitedInfo);
assert(rateLimitedText.includes("15") && rateLimitedText.includes("34") && rateLimitedText.includes("限频调整"), rateLimitedText);

// Pending config change (15 -> 300 while health still reports 15) must NOT claim rate-limiting!
const pendingInfo = app.getRefreshInfo(
  { refresh_seconds: 300 },
  { refresh_seconds: 15, effective_refresh_seconds: 15 },
  null
);
assert.strictEqual(pendingInfo.pending, true);
assert.strictEqual(pendingInfo.rateLimited, false);
assert.strictEqual(pendingInfo.activeSeconds, 15);
const pendingText = app.formatIntervalSummary(pendingInfo);
assert(pendingText.includes("15") && pendingText.includes("300") && pendingText.includes("下轮生效"), pendingText);
assert(!pendingText.includes("限频调整"), pendingText);

const pendingStale = app.evaluateStale({
  nowMs: baseMs,
  refreshSeconds: 300,
  healthRefreshSeconds: 15,
  effectiveRefreshSeconds: 15,
  health: { symbols: { "US.SPY": { fetching: true } } },
  snapshot: { symbol: "US.SPY", data_source: "futu_opend", fetch_finished_utc: "2026-12-09T19:59:00Z" }
});
assert.strictEqual(pendingStale.stale, true);
assert.strictEqual(pendingStale.thresholdSeconds, 45);

// Config body timeout must reject rather than returning { ok: true, body: null }.
(async () => {
  global.fetch = (_url, opts) => Promise.resolve({
    ok: true,
    status: 200,
    json: () => new Promise((_resolve, reject) => {
      opts.signal.addEventListener("abort", () => {
        const err = new Error("aborted");
        err.name = "AbortError";
        reject(err);
      });
    })
  });
  let threw = false;
  try {
    await app.fetchResponseJson("/api/config", { method: "PUT" }, 25);
  } catch (err) {
    threw = err && err.name === "AbortError";
  }
  assert.strictEqual(threw, true);
  console.log(JSON.stringify({ ok: true }));
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
    result = subprocess.run(
        [node, "-e", script, str(WEB / "app.js")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == {"ok": True}
