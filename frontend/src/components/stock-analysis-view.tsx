"use client"

import { useState, useEffect, useCallback, useRef } from "react"
import { useRouter } from "next/navigation"
import { Term } from "@/components/info-popover"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs"
import { KlineChart } from "@/components/charts/kline-chart"
import { StatCard } from "@/components/stat-card"
import { OverviewTab } from "@/components/stock/overview-tab"
import { UpdatedAt } from "@/components/updated-at"
import { Button } from "@/components/ui/button"
import { ProfileTab } from "@/components/stock/profile-tab"
import { ChipTab } from "@/components/stock/chip-tab"
import { NewsTab } from "@/components/stock/news-tab"
import { TickerSearch } from "@/components/ticker-search"
import type { StockData } from "@/lib/types"
import { HELP } from "@/lib/help"
import { SearchX, Star } from "lucide-react"
import { addRecent } from "@/lib/recent"
import { useWatchlist, toggleWatchlist } from "@/lib/watchlist"
import { changeTone, formatChange, formatDate, formatTimeShort } from "@/lib/utils"
import { MACD_POSITION, describeMacdCross, describeRsi, describeVolumeRatio, getIndicatorReadings } from "@/lib/indicator-summary"
import { INDICATOR_HELP, IndicatorGuide } from "@/components/indicator-help"

// ─── K 線週期 / 區間 ──────────────────────────────────────────────────────────
// 日/週/月：可選資料區間。分鐘線（5/15/30/60分）固定用一個夠用的近期區間，不額外讓使用者選。

const DAY_PERIODS = [
  { label: "1M", value: "1mo" },
  { label: "3M", value: "3mo" },
  { label: "6M", value: "6mo" },
  { label: "1Y", value: "1y" },
]
const WEEK_PERIODS = [
  { label: "1Y", value: "1y" },
  { label: "2Y", value: "2y" },
  { label: "5Y", value: "5y" },
]
const MONTH_PERIODS = [
  { label: "5Y", value: "5y" },
  { label: "10Y", value: "10y" },
  { label: "全部", value: "max" },
]

const INTERVALS = [
  { label: "5分", value: "5m", fixedPeriod: "5d", hint: "分鐘線資料僅涵蓋近 5 個交易日" },
  { label: "15分", value: "15m", fixedPeriod: "5d", hint: "分鐘線資料僅涵蓋近 5 個交易日" },
  { label: "30分", value: "30m", fixedPeriod: "1mo", hint: "分鐘線資料僅涵蓋近 1 個月" },
  { label: "60分", value: "60m", fixedPeriod: "3mo", hint: "分鐘線資料僅涵蓋近 3 個月" },
  { label: "日", value: "1d", periods: DAY_PERIODS, defaultPeriod: "6mo" },
  { label: "週", value: "1wk", periods: WEEK_PERIODS, defaultPeriod: "2y" },
  { label: "月", value: "1mo", periods: MONTH_PERIODS, defaultPeriod: "10y" },
] as const

type Interval = (typeof INTERVALS)[number]["value"]

function defaultPeriod(value: Interval) {
  const iv = INTERVALS.find((i) => i.value === value)!
  return "periods" in iv ? iv.defaultPeriod : iv.fixedPeriod
}

// 日／週／月 K 往左看到底時，依序改要更長的區間
const HISTORY_PERIODS = ["1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"]

// ─── Main component ───────────────────────────────────────────────────────────

const TABS = [["overview", "總覽"], ["chart", "K 線圖"], ["stats", "速查指標"], ["chip", "籌碼面"], ["profile", "基本面"], ["news", "新聞"]] as const

export function StockAnalysisView({ initialTicker, initialTab = "", initialInterval }: { initialTicker: string; initialTab?: string; initialInterval: Interval }) {
  const router = useRouter()
  const activeTicker = initialTicker
  const [refreshKey, setRefreshKey] = useState(0)
  const [saveError, setSaveError] = useState(false)
  const [interval, setIntervalValue] = useState(initialInterval)
  const [period, setPeriod] = useState<string>(defaultPeriod(initialInterval))
  const [loadedPeriod, setLoadedPeriod] = useState(period) // 往左載入後會比選的區間長
  const [olderState, setOlderState] = useState<"idle" | "loading" | "failed">("idle")
  const loadingOlderRef = useRef(false)
  const [data, setData] = useState<StockData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [staleAdjust, setStaleAdjust] = useState(false)
  const [refreshFailed, setRefreshFailed] = useState(false)
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const watchlist = useWatchlist()
  const inWatchlist = watchlist.includes(activeTicker)

  const [tab, setTab] = useState<string>(TABS.some(([value]) => value === initialTab) ? initialTab : "overview")
  // 分頁記在網址：重新整理、分享連結、換股票都留在同一個分頁
  function openTab(next: string) {
    setTab(next)
    window.history.replaceState(null, "", `?tab=${next}`)
  }

  const activeInterval = INTERVALS.find((iv) => iv.value === interval)!
  // 分鐘線資料跟中台五檔/分時快取同週期（30 秒 TTL），日/週/月線跟中台 K 線快取同週期（60 秒 TTL）
  const refreshMs = activeInterval.value.endsWith("m") ? 30_000 : 60_000

  const fetchData = useCallback(async (ticker: string, p: string, iv: string, silent = false) => {
    setRefreshKey((key) => key + 1)
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl

    if (!silent) {
      setLoading(true)
      setLoadedPeriod(p)
      setOlderState("idle")
      // 換代碼/週期時立刻清掉舊資料——不然轉圈的當下，標題列還會顯示上一支股票的
      // 名稱/價格，看起來像新代碼查到了舊資料。背景靜默刷新（silent）不清，避免每次
      // 自動刷新都閃一下。
      setData(null)
      setError(null)
      setStaleAdjust(false)
      setRefreshFailed(false)
    }

    try {
      const res = await fetch(`/api/stock/${ticker}?period=${p}&interval=${iv}`, { signal: ctrl.signal })
      const json = await res.json()
      if (!res.ok) {
        // 還原價失效時舊價格不能再看；其他背景更新失敗則保留舊值
        if (silent && !json.stale_adjust) throw new Error("refresh failed")
        setStaleAdjust(json.stale_adjust === true)
        setData(null)
        setError(json.error ?? "暫時無法載入這檔股票")
        return false
      }
      setData(json)
      if (!silent) addRecent({ ticker, name: json.name ?? ticker })
      setError(null)
      setStaleAdjust(false)
      setRefreshFailed(false)
      setLastUpdated(new Date())
      return true
    } catch (e: unknown) {
      if (e instanceof Error && e.name === "AbortError") return null
      if (silent) setRefreshFailed(true)
      else setError("暫時無法載入這檔股票，資料服務可能未啟動")
      return false
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchData(activeTicker, period, interval)
  }, [activeTicker, period, interval, fetchData])

  async function loadOlder() {
    const next = interval.endsWith("m") ? undefined : HISTORY_PERIODS[HISTORY_PERIODS.indexOf(loadedPeriod) + 1]
    if (!next || loadingOlderRef.current) return
    loadingOlderRef.current = true
    setOlderState("loading")
    const loaded = await fetchData(activeTicker, next, interval, true)
    loadingOlderRef.current = false
    if (loaded == null) return // 已換股票或區間
    if (loaded) setLoadedPeriod(next)
    setOlderState(loaded ? "idle" : "failed")
  }

  // 定期背景刷新：分頁在背景時暫停，切回前景立刻補刷一次
  useEffect(() => {
    function tick() {
      if (document.hidden || loadingOlderRef.current) return // 不打斷正在載入的歷史
      fetchData(activeTicker, loadedPeriod, interval, true)
    }
    const timer = setInterval(tick, refreshMs)
    function onVisible() {
      if (!document.hidden) tick()
    }
    document.addEventListener("visibilitychange", onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener("visibilitychange", onVisible)
    }
  }, [activeTicker, loadedPeriod, interval, refreshMs, fetchData])

  function handleIntervalChange(value: string) {
    const iv = INTERVALS.find((i) => i.value === value)
    if (!iv) return
    setIntervalValue(iv.value)
    setPeriod(defaultPeriod(iv.value))
  }

  const latest = data?.latest
  const readings = data ? getIndicatorReadings(data) : null
  const barUnit = interval === "1d" ? "1 個交易日" : interval === "1wk" ? "1 週"
    : interval === "1mo" ? "1 個月" : `${parseInt(interval)} 分鐘`

  return (
    <div className="mx-auto max-w-[80rem] space-y-3 px-4 py-4 md:px-6">
      {/* ── 股價與搜尋 ── */}
      <div className="flex flex-col-reverse gap-3 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-xl font-semibold text-white">
              {data?.name && data.name !== activeTicker && <span className="mr-2">{data.name}</span>}
              <span className={data?.name ? "font-normal text-zinc-400" : ""}>{activeTicker}</span>
            </h1>
            {!error && (
              <button
                onClick={() => setSaveError(!toggleWatchlist(activeTicker))}
                aria-label={inWatchlist ? "移出自選股" : "加入自選股"}
                aria-pressed={inWatchlist}
                className="-my-2 flex size-11 shrink-0 items-center justify-center rounded-lg text-zinc-400 transition-colors hover:text-amber-400"
              >
                <Star size={18} className={inWatchlist ? "fill-amber-400 text-amber-400" : ""} />
              </button>
            )}
          </div>
          {loading && <Skeleton className="mt-1 h-10 w-64 bg-zinc-900" />}
          {!loading && latest && (
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="text-[2rem] font-semibold leading-10 tracking-[-0.025em] tabular-nums text-white">{latest.price.toLocaleString()}</span>
              <span className={`rounded-md px-2 py-0.5 text-sm font-medium tabular-nums ${changeTone(latest.change)}`}>{formatChange(latest.change, latest.change_pct)}</span>
              <span className="flex items-center gap-2 text-[0.8125rem] tabular-nums text-zinc-400">
                {latest.no_price_limit ? "無漲跌幅限制" : (
                  <Term help={HELP.priceLimit}>漲停 <span className="text-red-400">{latest.limit_up ?? "—"}</span>　跌停 <span className="text-emerald-400">{latest.limit_down ?? "—"}</span>{latest.limit_date && `（${formatDate(latest.limit_date).slice(5)}）`}</Term>
                )}
                {lastUpdated && data?.source_status !== "cache_only" && <UpdatedAt value={lastUpdated.toISOString()} />}
              </span>
            </div>
          )}
        </div>
        <div className="w-full md:w-72">
          <TickerSearch onSelect={(t) => router.push(`/stock/${encodeURIComponent(t)}?tab=${tab}`)} placeholder="換一檔：代碼或名稱" />
        </div>
      </div>
      {saveError && <p role="alert" className="text-sm text-amber-300">無法儲存自選股，請檢查瀏覽器儲存空間或權限。</p>}
      {!error && data?.source_status === "cache_only"
        ? <p role="status" className="text-sm text-amber-300">行情來源暫無回應，顯示本機庫存（資料至 {String(data.candles.at(-1)?.time ?? "—")}）</p>
        : !error && data && refreshFailed && lastUpdated && <p role="status" className="text-sm text-amber-300">更新失敗，顯示上次成功的資料：{formatTimeShort(lastUpdated.toISOString())}</p>}

      {error ? (
        <div className="surface flex flex-col items-center gap-3 px-6 py-20 text-center">
          <SearchX size={32} aria-hidden="true" className="text-zinc-500" />
          <p role="alert" className="text-sm text-zinc-200">{error}</p>
          <p className="text-[0.8125rem] text-zinc-400">{staleAdjust ? "已隱藏舊價格與指標，資料恢復後會自動更新。" : "可以用上方的搜尋換一檔，或再試一次。"}</p>
          <Button variant="outline" className="h-11 border-zinc-700 px-4" onClick={() => fetchData(activeTicker, period, interval)}>重試</Button>
        </div>
      ) : (
          <Tabs value={tab} onValueChange={(value) => openTab(String(value))} className="gap-3">
            <div className="overflow-x-auto [scrollbar-width:none]">
              <TabsList className="h-10! w-max bg-zinc-900 max-md:h-12!">
                {TABS.map(([value, label]) => <TabsTrigger key={value} value={value} className="px-3">{label}</TabsTrigger>)}
              </TabsList>
            </div>

            <TabsContent value="overview">
              <OverviewTab ticker={activeTicker} refreshKey={refreshKey} data={data} intervalLabel={`${activeInterval.label} K`} openTab={openTab} />
            </TabsContent>

            {/* 週期在這裡切換；速查指標與總覽的技術訊號沿用，並標明是哪種 K */}
            {tab === "chart" && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                  <Segments label="K 線週期" value={interval} options={INTERVALS} onChange={handleIntervalChange} />
                  {"periods" in activeInterval ? <Segments label="時間區間" value={period} options={activeInterval.periods} onChange={setPeriod} /> : (
                    <span className="flex items-center gap-2 text-[0.8125rem] text-zinc-400">
                      <button type="button" onClick={() => setPeriod(period === "1d" ? activeInterval.fixedPeriod : "1d")} aria-pressed={period === "1d"}
                        className="h-9 rounded-lg border border-zinc-700 px-3 text-sm text-zinc-300 hover:text-white aria-pressed:bg-zinc-700 aria-pressed:text-white max-md:h-11">只看今日</button>
                      {activeInterval.hint}
                    </span>
                  )}
                </div>
                <p className="text-[0.8125rem] leading-relaxed text-zinc-400" aria-live="polite">
                  每根 K 棒代表 {barUnit}，SMA20 就是最近 20 根的平均。
                  {data && `目前 ${data.candles.length} 根。`}
                  {"periods" in activeInterval && "往左拖曳或縮小，會載入更早的資料。"}
                  {latest?.bar_change != null && `最後一根比前一根 ${formatChange(latest.bar_change, latest.bar_change_pct)}。`}
                </p>
              </div>
            )}

            {/* 圖表 */}
            <TabsContent value="chart" className="space-y-3">
              <div className="surface p-3">
              {loading && (
                <div className="space-y-1.5">
                  <Skeleton className="h-125 w-full bg-zinc-800" />
                  <Skeleton className="h-30 w-full bg-zinc-800" />
                  <Skeleton className="h-30 w-full bg-zinc-800" />
                  <Skeleton className="h-30 w-full bg-zinc-800" />
                </div>
              )}
              {!loading && data && (
                <KlineChart
                  key={`${activeTicker}:${interval}:${period}`}
                  candles={data.candles}
                  volume={data.volume}
                  sma20={data.sma20}
                  sma60={data.sma60}
                  volumeSma5={data.volume_sma5}
                  volumeSma10={data.volume_sma10}
                  rsi={data.rsi}
                  macd={data.macd}
                  kd={data.kd}
                  atr14={data.atr14}
                  onReachStart={loadOlder}
                  olderStatus={olderState === "loading" ? "載入更早的資料…" : olderState === "failed" ? "更早的資料載入失敗，再往左拖一次重試" : undefined}
                />
              )}
              </div>
              <IndicatorGuide />
            </TabsContent>

            {/* 速查 StatCard */}
            <TabsContent value="stats">
              <p className="mb-3 text-[0.8125rem] leading-relaxed text-zinc-400">依{activeInterval.label} K 計算，要換週期請到 K 線圖。滑過或點按有虛線的名稱可看說明；最新 K 棒可能尚未收完，成交量需等收完後再比較。</p>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {loading ? (
                  [...Array(10)].map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)
                ) : latest && readings ? (
                  <>
                    <StatCard
                      label="現價 / 今日漲跌"
                      value={latest.price.toLocaleString()}
                      change={{ text: formatChange(latest.change, latest.change_pct), value: latest.change }}
                      hint="多數台股一天最多漲跌 10%，無法保證以目標價成交"
                      help={HELP.price}
                    />
                    <StatCard
                      label="RSI (14)"
                      value={readings.rsi?.toFixed(1) ?? "—"}
                      hint={describeRsi(readings.rsi)}
                      help={INDICATOR_HELP.rsi}
                    />
                    <StatCard
                      label="MACD 線的位置"
                      value={latest.macd_position ? MACD_POSITION[latest.macd_position] : "—"}
                      hint={latest.macd_position == null ? "資料不足或無有效數值，暫不判讀" : `MACD ${readings.macdLine?.toFixed(2)}／訊號線 ${readings.macdSignal?.toFixed(2)}；${describeMacdCross(latest.macd_cross)}`}
                      help={INDICATOR_HELP.macd}
                    />
                    <StatCard
                      label="量比（前 5 根）"
                      value={readings.volumeRatio == null ? "—" : `${readings.volumeRatio.toFixed(2)} 倍`}
                      hint={describeVolumeRatio(readings.volumeRatio)}
                      help={INDICATOR_HELP.ratio}
                    />
                    <StatCard label="SMA20" value={readings.sma20?.toFixed(2) ?? "—"}
                      hint={readings.sma20 == null ? "需至少 20 根有效 K 棒" : "最近 20 根的平均收盤價"} help={INDICATOR_HELP.sma} />
                    <StatCard label="KD (9,3,3)" value={readings.k == null || readings.d == null ? "—" : `K ${readings.k.toFixed(1)} / D ${readings.d.toFixed(1)}`}
                      hint={readings.k == null || readings.d == null ? "需至少 9 根有效 K 棒" : "80／20 為常用高低檔參考，不保證反轉"} help={INDICATOR_HELP.kd} />
                    <StatCard label="ATR (14)" value={readings.atr14 == null ? "—" : `${readings.atr14.toFixed(2)} 元`}
                      hint={readings.atr14 == null ? "需至少 15 根有效 K 棒" : "近期真實波動幅度，不表示漲跌方向"} help={INDICATOR_HELP.atr} />
                    <StatCard label="SMA60" value={readings.sma60?.toFixed(2) ?? "—"}
                      hint={readings.sma60 == null ? "需至少 60 根有效 K 棒" : "最近 60 根的平均收盤價"} help={INDICATOR_HELP.sma} />
                    <StatCard label="5 期均量" value={readings.volumeSma5?.toLocaleString("zh-TW", { maximumFractionDigits: 0 }) ?? "—"}
                      hint="最近 5 根平均成交量，包含本根" help={INDICATOR_HELP.volume} />
                    <StatCard label="10 期均量" value={readings.volumeSma10?.toLocaleString("zh-TW", { maximumFractionDigits: 0 }) ?? "—"}
                      hint="最近 10 根平均成交量，包含本根" help={INDICATOR_HELP.volume} />
                  </>
                ) : null}
              </div>
            </TabsContent>

            {/* 籌碼面 */}
            <TabsContent value="chip">
              <ChipTab ticker={activeTicker} />
            </TabsContent>

            {/* 基本面 */}
            <TabsContent value="profile">
              <ProfileTab ticker={activeTicker} />
            </TabsContent>

            {/* 新聞 */}
            <TabsContent value="news">
              <NewsTab ticker={activeTicker} />
            </TabsContent>
          </Tabs>
      )}
    </div>
  )
}

function Segments({ label, value, options, onChange }: { label: string; value: string; options: readonly { label: string; value: string }[]; onChange: (value: string) => void }) {
  return (
    <ToggleGroup aria-label={label} value={[value]} onValueChange={(values) => { if (values.length) onChange(values[0]) }} className="gap-0.5 rounded-lg bg-zinc-900 p-[3px]">
      {options.map((option) => (
        <ToggleGroupItem key={option.value} value={option.value}
          className="h-8 min-w-10 rounded-md px-2.5 text-sm text-zinc-400 aria-pressed:bg-zinc-700 aria-pressed:text-white max-md:h-11">{option.label}</ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
