import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import vm from "node:vm"
import ts from "typescript"

const require = createRequire(import.meta.url)
function harness(file, overrides = {}) {
  const slots = [], pending = []
  let index = 0
  const react = {
    useState(initial) {
      const key = index++
      if (!(key in slots)) slots[key] = typeof initial === "function" ? initial() : initial
      return [slots[key], (next) => { slots[key] = typeof next === "function" ? next(slots[key]) : next }]
    },
    useRef(initial) { return react.useState(() => ({ current: initial }))[0] },
    useId() { return react.useState("search-id")[0] },
    useMemo(callback, deps) {
      const key = index++
      if (!slots[key] || deps.some((dep, i) => dep !== slots[key].deps[i])) slots[key] = { deps, value: callback() }
      return slots[key].value
    },
    useCallback(callback, deps) { return react.useMemo(() => callback, deps) },
    useEffect(callback, deps) {
      const key = index++
      if (!slots[key] || deps.some((dep, i) => dep !== slots[key].deps[i])) {
        slots[key]?.cleanup?.()
        slots[key] = { deps }
        pending.push(() => { slots[key].cleanup = callback() })
      }
    },
    useSyncExternalStore(_subscribe, snapshot) { return snapshot() },
  }
  const exports = {}
  const code = ts.transpileModule(readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const context = {
    exports, console, AbortController, Event, Date,
    fetch: (...args) => overrides.fetch(...args),
    window: overrides.window,
    document: overrides.document ?? { addEventListener() {}, removeEventListener() {}, hidden: false },
    setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
    require(name) {
      if (name === "react") return react
      if (name === "react/jsx-runtime") return require(name)
      if (name in overrides.modules) return overrides.modules[name]
      if (name === "@/lib/utils") return new Proxy({}, { get: () => () => "" })
      return new Proxy({}, { get: (_obj, key) => key })
    },
  }
  overrides.modules ??= {}
  vm.runInNewContext(code, context, { filename: file })
  return {
    exports,
    render(name, props = {}) {
      index = 0
      const tree = exports[name](props)
      pending.splice(0).forEach((effect) => effect())
      return tree
    },
    slots,
  }
}
function nodes(tree) {
  if (!tree || typeof tree !== "object") return []
  if (Array.isArray(tree)) return tree.flatMap(nodes)
  return [tree, ...nodes(tree.props?.children)]
}
const settle = () => new Promise((resolve) => setImmediate(resolve))

for (const failure of [() => Promise.resolve({ ok: false }), () => Promise.reject(new Error("offline"))]) {
  let requests = 0
  const h = harness("components/screening-sample.tsx", { window: { location: { hash: "" } }, fetch: () => ++requests === 1 ? failure() : Promise.resolve({ ok: true, json: async () => ({ results: [], allocation: [], market_environment: "多頭", updated_at: "2026-10-21" }) }) })
  h.render("ScreeningSample")
  await settle()
  let tree = h.render("ScreeningSample")
  assert(nodes(tree).some((node) => node.props?.role === "alert"), "screening failure is visible")
  await nodes(tree).find((node) => node.props?.onClick && node.props?.disabled === false).props.onClick()
  tree = h.render("ScreeningSample")
  assert(!nodes(tree).some((node) => node.props?.role === "alert"), "screening retry recovers")
}

let raw = '["2330"]', failRead = false, failWrite = false
const store = harness("lib/watchlist.ts", { window: {
  localStorage: {
    getItem() { if (failRead) throw new Error("SecurityError"); return raw },
    setItem(_key, value) { if (failWrite) throw new Error("QuotaExceededError"); raw = value },
  }, dispatchEvent() {},
} }).exports
assert.equal(store.useWatchlist().join(), "2330")
failRead = true
assert.equal(store.toggleWatchlist("2454"), false, "unreadable storage cannot overwrite existing list")
assert.equal(raw, '["2330"]')
failRead = false
failWrite = true
assert.equal(store.toggleWatchlist("2454"), false, "failed save is reported")
assert.equal(store.useWatchlist().join(), "2330", "failed save does not alter snapshot")
failWrite = false
assert.equal(store.toggleWatchlist("2454"), true)
assert.equal(store.useWatchlist().join(), "2330,2454")
assert.equal(store.removeFromWatchlist("2330"), true)
assert.equal(store.useWatchlist().join(), "2454")
raw = "invalid-json"
assert.equal(store.useWatchlist().length, 0)
assert.equal(store.toggleWatchlist("2330"), true, "readable corrupt storage can recover")
assert.equal(store.useWatchlist().join(), "2330")

for (const [file, name, payload] of [
  ["components/market/intraday-section.tsx", "MarketIntradaySection", { points: [{ time: 1, price: 2 }], prev_close: 1 }],
]) {
  let requests = 0
  const h = harness(file, { fetch: async () => { requests++; return { ok: true, json: async () => payload } } })
  h.render(name, { ticker: "2330", refreshKey: 0 })
  await settle()
  h.render(name, { ticker: "2330", refreshKey: 0 })
  assert.equal(requests, 1)
  h.render(name, { ticker: "2330", refreshKey: 1 })
  await settle()
  assert.equal(requests, 2, `${name} follows parent refresh`)
}

{
  let requests = 0, ok = true
  const h = harness("lib/use-api.ts", { fetch: async () => { requests++; return { ok, json: async () => requests } } })
  const read = async (key) => { h.render("useApi", ["/x", key]); await settle(); return h.render("useApi", ["/x", key]) }
  h.exports.hook = h.exports.useApi
  h.exports.useApi = ([url, key]) => h.exports.hook(url, key)
  assert.equal((await read(0)).data, 1)
  assert.equal((await read(1)).data, 2, "shared loader follows parent refresh")
  ok = false
  const stale = await read(2)
  assert(stale.data === 2 && stale.failed, "failed refresh keeps old data and says so")
}

let selectedTicker
const search = harness("components/ticker-search.tsx", { fetch: async () => ({ ok: true, json: async () => [{ ticker: "2330", name: "TSMC" }, { ticker: "2454", name: "MediaTek" }] }) })
const searchProps = { onSelect(ticker) { selectedTicker = ticker } }
let input = nodes(search.render("TickerSearch", searchProps)).find((node) => node.props?.role === "combobox")
assert(input.props["aria-label"])
assert.equal(input.props["aria-expanded"], false)
input.props.onChange({ target: { value: "23" } })
search.render("TickerSearch", searchProps)
await new Promise((resolve) => setTimeout(resolve, 220))
input = nodes(search.render("TickerSearch", searchProps)).find((node) => node.props?.role === "combobox")
assert.equal(input.props["aria-expanded"], true)
input.props.onKeyDown({ key: "ArrowDown", preventDefault() {} })
const searchTree = search.render("TickerSearch", searchProps)
input = nodes(searchTree).find((node) => node.props?.role === "combobox")
const activeOption = nodes(searchTree).find((node) => node.props?.id === input.props["aria-activedescendant"])
assert(activeOption.props["aria-selected"])
input.props.onKeyDown({ key: "Enter" })
assert.equal(selectedTicker, "2454", "keyboard selection agrees with announced active option")

const typed = async (value, found) => {
  const h = harness("components/ticker-search.tsx", { fetch: async () => ({ ok: true, json: async () => found }) })
  const box = () => nodes(h.render("TickerSearch", searchProps)).find((node) => node.props?.role === "combobox")
  selectedTicker = undefined
  box().props.onChange({ target: { value } })
  box().props.onKeyDown({ key: "Enter" }) // 建議清單還沒出現就按 Enter
  await settle()
  const alert = nodes(h.render("TickerSearch", searchProps)).find((node) => node.props?.role === "alert")
  return [selectedTicker, alert?.props.children]
}
assert.deepEqual(await typed("00631l", []), ["00631L", undefined], "a code opens directly")
assert.deepEqual(await typed("台積電", [{ ticker: "9999", name: "台積電二" }, { ticker: "2330", name: "台積電" }]), ["2330", undefined], "a name resolves to its code")
const [none, note] = await typed("沒這家", [])
assert(none === undefined && note.includes("找不到"), "an unknown name stays on the page")

{
  const waiting = []
  const h = harness("components/ticker-search.tsx", { fetch: () => new Promise((resolve) => waiting.push(resolve)) })
  const box = () => nodes(h.render("TickerSearch", searchProps)).find((node) => node.props?.role === "combobox")
  selectedTicker = undefined
  box().props.onChange({ target: { value: "台積電" } })
  box().props.onKeyDown({ key: "Enter" })
  box().props.onChange({ target: { value: "2317" } })
  waiting[0]({ ok: true, json: async () => [{ ticker: "2330", name: "台積電" }] })
  await settle()
  assert.equal(selectedTicker, undefined, "a superseded lookup does not navigate")
}

const charts = []
function createChart() {
  const scale = { range: null, applyOptions() {}, width: () => 100,
    getVisibleLogicalRange() { return this.range }, setVisibleLogicalRange(range) { this.range = range } }
  const chart = { scale, timeScale: () => scale, panes: () => [], remove() {},
    addSeries: () => ({ setData() {}, createPriceLine() {}, priceScale: () => ({ applyOptions() {} }) }) }
  charts.push(chart)
  return chart
}
const chartModule = { createChart, createSeriesMarkers() {}, ColorType: { Solid: 0 }, CrosshairMode: { Magnet: 0 }, LineStyle: { Dashed: 0 } }
const chart = harness("components/charts/kline-chart.tsx", { modules: {
  "lightweight-charts": chartModule, "@/lib/chart-zoom-bound": { boundChartZoom: () => () => {} },
} })
const props = { candles: [{ time: "2026-10-21", high: 2, low: 1 }], volume: [], sma20: [], sma60: [], volumeSma5: [], volumeSma10: [], rsi: [], macd: { line: [], signal: [], histogram: [] }, kd: { k: [], d: [] }, atr14: [] }
chart.render("KlineChart", props)
chart.slots[0].current = {}
chart.render("KlineChart", { ...props, candles: [...props.candles] })
charts[0].scale.range = { from: 12, to: 40 }
chart.render("KlineChart", { ...props, candles: [...props.candles] })
assert.deepEqual({ ...charts[1].scale.range }, { from: 12, to: 40 }, "background refresh preserves visible chart range")
const older = Array.from({ length: 5 }, (_, i) => ({ time: `2026-10-1${i}`, high: 2, low: 1 }))
let requested = 0
const chartArea = nodes(chart.render("KlineChart", { ...props, candles: [...older, ...props.candles], onReachStart: () => requested++ }))
  .find((node) => node.props?.onWheelCapture).props
assert.deepEqual({ ...charts[2].scale.range }, { from: 17, to: 45 }, "older bars keep the view on the same dates")
chartArea.onWheelCapture({ deltaX: 0, deltaY: 1 })
assert.equal(requested, 0, "away from the left edge nothing is loaded")
charts[2].scale.range = { from: 0, to: 45 }
chartArea.onWheelCapture({ deltaX: 0, deltaY: -1 })
assert.equal(requested, 0, "zooming in does not load")
chartArea.onWheelCapture({ deltaX: 0, deltaY: 1 })
chartArea.onPointerDownCapture({ clientX: 0 })
chartArea.onPointerMoveCapture({ clientX: 50, buttons: 1 })
chartArea.onPointerMoveCapture({ clientX: 90, buttons: 1 })
assert.equal(requested, 2, "zooming out and dragging at the left edge each load once")
const { readSettings } = harness("lib/settings.ts", { modules: { "@/lib/ai-providers": harness("lib/ai-providers.ts").exports } }).exports
const { saveSetting } = harness("lib/settings.ts", { document: { get cookie() { throw new Error("SecurityError") }, set cookie(_value) { throw new Error("SecurityError") } } }).exports
assert.equal(saveSetting("home", "stock"), false, "blocked cookies are reported, not thrown")
const saved = { "setting-home": "watchlist", "setting-tab": "//evil.example", "setting-interval": "1wk" }
assert.deepEqual({ ...readSettings((name) => saved[name]) }, { home: "watchlist", text: "standard", tab: "overview", interval: "1wk", turnover: "0", ai: "off", provider: "claude" },
  "saved settings apply; unknown or missing values fall back to defaults")

const { parseCards, formatCards } = harness("lib/settings.ts").exports
assert.equal(formatCards(parseCards()), "watchlist.volume.movers.streaks.picks.margin")
assert.equal(formatCards(parseCards("picks.-volume.nope.picks")), "picks.-volume.watchlist.movers.streaks.margin", "bad or repeated cards are dropped, new ones appear last")

let stored = '["2330"]'
const lists = harness("lib/watchlist.ts", { window: { localStorage: { getItem: () => stored, setItem: (_key, value) => { stored = value } }, dispatchEvent() {} } }).exports
assert.deepEqual({ ...lists.importWatchlist("\uFEFF2330 台積電\r\n0050,00631l、2887Z1\n0050\nhello") }, { found: 4, added: 3 })
assert.equal(stored, '["2330","0050","00631L","2887Z1"]', "import adds new tickers and keeps existing ones")
assert.equal(lists.addToWatchlist("2330"), true)
assert.equal(JSON.parse(stored).length, 4, "adding a listed ticker neither duplicates nor removes it")
assert.deepEqual({ ...lists.importWatchlist("no codes") }, { found: 0, added: 0 })

const { buildCandidates, selectCandidates } = harness("lib/candidates.ts").exports
const tech = (ticker, turnover, rsi) => ({ ticker, name: ticker, industry: "半導體業", turnover, rsi, close: 1, volume_ratio: 2, score: 90, patterns: [] })
const fund = (ticker, roe) => ({ ticker, name: ticker, industry: "食品工業", roe, revenue_yoy: [1, 2, 3], f_score: [6, 8], period: "2026-09-30", revenue_month: "2026-11", technical: false })
const merged = buildCandidates(
  { as_of: "2026-12-28", passed: [tech("1101", 5e7, null), tech("2330", 9e9, 60), tech("2317", 2e9, 50)] },
  { passed: [fund("2330", 30), fund("1210", 40)], statuses: { 1101: "failed" } },
  { stocks: { 2330: [{ id: "a", positive: true, label: "" }], 2317: [{ id: "b", positive: false, label: "" }] } })
const base = { view: "technical", query: "", industry: "", chipOnly: false, minTurnover: 0, sort: "turnover", desc: true }
const pick = (change) => Array.from(selectCandidates(merged, { ...base, ...change }), (stock) => stock.ticker).join()
assert.equal(pick({}), "2330,2317,1101")
assert.equal(pick({ view: "both" }), "2330", "both needs technical and fundamental")
assert.equal(pick({ view: "fundamental", sort: "roe", minTurnover: 1e8 }), "1210,2330", "turnover limit does not hide stocks without a quote")
assert.equal(pick({ minTurnover: 1e8 }), "2330,2317")
assert.equal(pick({ chipOnly: true }), "2330", "margin warnings are not institutional buying")
assert.equal(pick({ sort: "rsi", desc: false }), "2317,2330,1101", "missing values stay last in either direction")
assert.equal(pick({ query: "23", industry: "半導體業" }), "2330,2317")
assert.equal(merged.find((stock) => stock.ticker === "1101").fundamental, "failed")
assert.equal(merged.find((stock) => stock.ticker === "1210").technical, false)
assert.equal(buildCandidates(null, { passed: [fund("1210", 40)], statuses: {} }, null)[0].technical, null, "an unloaded scan is unknown, not a failure")

const { institutionalStreaks, marginSurges } = harness("lib/stock-lists.ts").exports
const buy = (id, days, share) => ({ id, positive: true, label: `${id === "trust_streak" ? "投信" : "外資"}連買 ${days} 日`, days, share })
const surge = (growth, balance) => ({ id: "margin_surge", positive: false, label: "", growth, balance })
const chips = { names: { 1: "一" }, stocks: {
  1: [buy("foreign_streak", 5, 0.01), buy("trust_streak", 8, 0.002)], 2: [buy("foreign_streak", 8, 0.03)], 3: [buy("trust_streak", 8, null)],
  4: [surge(0.2, 900)], 5: [surge(3, 40)], 6: [surge(0.5, 500)] } }
assert.equal(Array.from(institutionalStreaks(chips), (s) => `${s.ticker}${s.signal.days}`).join(), "28,18,38", "longest streak first, then share of the company; one row per stock")
assert.equal(Array.from(marginSurges(chips), (s) => s.ticker).join(), "6,4", "tiny margin balances are left out")

let recentRaw = "broken"
const recent = harness("lib/recent.ts", { window: { localStorage: { getItem: () => recentRaw, setItem: (_key, value) => { recentRaw = value }, removeItem() { recentRaw = null } } } }).exports
assert.equal(recent.readRecent().length, 0, "corrupt history is ignored")
for (let i = 0; i < 10; i++) recent.addRecent({ ticker: `${i}`, name: `${i}` })
recent.addRecent({ ticker: "5", name: "5" })
assert.equal(Array.from(recent.readRecent(), (s) => s.ticker).join(), "5,9,8,7,6,4,3,2", "newest first, no repeats, at most eight")

console.log("PASS: stock lists, recent stocks, candidate list, settings, watchlist import, screening failure/retry, storage read/write failures, quote refresh, search label, chart range")
