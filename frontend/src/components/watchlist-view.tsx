"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { Star, X } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import { TickerSearch } from "@/components/ticker-search"
import { UpdatedAt } from "@/components/updated-at"
import { addToWatchlist, useWatchlist, removeFromWatchlist } from "@/lib/watchlist"
import { openSettings } from "@/lib/settings-dialog"
import { changeTone, formatChange, formatTimeShort } from "@/lib/utils"
import { NEUTRAL } from "@/lib/chart-colors"
import type { StockData, IntradaySeries } from "@/lib/types"

interface WatchRow {
  stock: StockData | null
  intraday: IntradaySeries | null
}

// 迷你走勢圖：虛線＝平盤參考（昨收），實線紅漲、綠跌、平盤灰。寬度跟著卡片伸縮
function Sparkline({ points, refValue }: { points: number[]; refValue: number }) {
  const width = 100
  const height = 40
  const all = [...points, refValue]
  const min = Math.min(...all)
  const range = Math.max(...all) - min
  // 上下各留 1，線才不會被切掉；全程平盤時畫在正中間
  const y = (v: number) => (range ? height - 1 - ((v - min) / range) * (height - 2) : height / 2).toFixed(1)
  const path = points.map((p, i) => `${i === 0 ? "M" : "L"} ${((i * width) / (points.length - 1)).toFixed(2)} ${y(p)}`).join(" ")
  const last = points[points.length - 1]
  const color = last > refValue ? "#f87171" : last < refValue ? "#34d399" : NEUTRAL // 同 text-red-400／text-emerald-400
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="h-12 w-full" aria-hidden="true">
      <path d={`${path} L ${width} ${y(refValue)} L 0 ${y(refValue)} Z`} fill={color} fillOpacity={0.1} />
      <line x1={0} y1={y(refValue)} x2={width} y2={y(refValue)} stroke="#71717a" strokeWidth={1} strokeDasharray="3,3" vectorEffect="non-scaling-stroke" />
      <path d={path} fill="none" stroke={color} strokeWidth={1.5} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

export function WatchlistView() {
  const tickers = useWatchlist()
  const [saveError, setSaveError] = useState(false)
  const [removed, setRemoved] = useState<{ ticker: string; name: string } | null>(null)
  const [rows, setRows] = useState<Record<string, WatchRow>>({})
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState<string[]>([])
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)

  const abortRef = useRef<AbortController | null>(null)

  const fetchQuotes = useCallback(async (list: string[], silent = false) => {
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl

    if (list.length === 0) {
      setRows({})
      setLoading(false)
      return
    }
    if (!silent) setLoading(true)
    try {
      const results = await Promise.all(
        list.map(async (ticker) => {
          const [stockRes, intradayRes] = await Promise.all([
            fetch(`/api/stock/${ticker}?period=1mo&interval=1d`, { signal: ctrl.signal }),
            fetch(`/api/stock/${ticker}/intraday`, { signal: ctrl.signal }),
          ])
          const stock = stockRes.ok ? ((await stockRes.json()) as StockData) : null
          const intraday = intradayRes.ok ? ((await intradayRes.json()) as IntradaySeries) : null
          const stale = !stockRes.ok && (await stockRes.json().catch(() => ({}))).stale_adjust === true
          return [ticker, { stock, intraday, stale }] as const
        })
      )
      // 背景更新失敗的項目保留舊值；還原價失效（503）時舊價格不能再看
      setRows((old) => Object.fromEntries(results.map(([ticker, row]) => [ticker, {
        stock: row.stock ?? (row.stale ? null : old[ticker]?.stock ?? null),
        intraday: row.intraday ?? old[ticker]?.intraday ?? null,
      }])))
      const failed = results.filter(([, row]) => !row.stock || !row.intraday).map(([ticker]) => ticker)
      setFailed(failed)
      if (!failed.length) setLastUpdated(new Date())
    } catch (e: unknown) {
      if (e instanceof Error && e.name === "AbortError") return
      setFailed(list)
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchQuotes(tickers)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tickers.join(","), fetchQuotes])

  // 定期背景刷新（報價/分時中台快取 30 秒 TTL），分頁在背景時暫停，切回前景立刻補刷一次
  useEffect(() => {
    function tick() {
      if (document.hidden) return
      fetchQuotes(tickers, true)
    }
    const timer = setInterval(tick, 30_000)
    function onVisible() {
      if (!document.hidden) tick()
    }
    document.addEventListener("visibilitychange", onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener("visibilitychange", onVisible)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tickers.join(","), fetchQuotes])

  return (
    <div className="mx-auto max-w-[80rem] space-y-3 px-4 py-4 md:px-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-semibold text-white">自選股</h1>
          {tickers.length > 0 && <span className="text-sm tabular-nums text-zinc-400">{tickers.length} 檔</span>}
          {lastUpdated && tickers.length > 0 && <UpdatedAt value={lastUpdated.toISOString()} />}
        </div>
        <div className="w-full md:w-72">
          <TickerSearch placeholder="加入一檔：代碼或名稱" onSelect={(ticker) => { setRemoved(null); setSaveError(!addToWatchlist(ticker)) }} />
        </div>
      </div>

      {Object.values(rows).some((r) => r.stock?.source_status === "cache_only") && (
        <p role="status" className="text-sm text-amber-300">部分股票行情來源暫無回應，價格是本機庫存的最後一筆，不是最新行情。</p>
      )}
      {failed.length > 0 && (
        <p role="status" className="text-sm text-amber-300">
          {failed.join("、")} 這次更新失敗，{lastUpdated ? `顯示的是上次成功的資料（全部成功的時間：${formatTimeShort(lastUpdated.toISOString())}）。` : "顯示「—」的是還沒取得資料，代碼可能不存在。"}
        </p>
      )}
      {saveError && <p role="alert" className="text-sm text-amber-300">無法儲存自選股，請檢查瀏覽器儲存空間或權限。</p>}
      {removed && !tickers.includes(removed.ticker) && (
        <p role="status" className="flex items-center gap-3 text-sm text-zinc-300">
          已移除 {removed.name}
          <button type="button" onClick={() => setSaveError(!addToWatchlist(removed.ticker))} className="min-h-9 rounded-lg border border-zinc-700 px-3 text-zinc-100 hover:bg-zinc-800 max-md:min-h-11">復原</button>
        </p>
      )}

      {tickers.length === 0 ? (
        <div className="surface flex flex-col items-center gap-3 px-6 py-16 text-center">
          <Star size={28} aria-hidden="true" className="text-zinc-500" />
          <p className="text-sm text-zinc-300">還沒有自選股</p>
          <p className="text-[0.8125rem] text-zinc-400">用上方的搜尋加入，或到個股頁點名稱旁的星星。</p>
        </div>
      ) : (
        <ul className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-4">
          {tickers.map((ticker) => {
            const row = rows[ticker]
            const latest = row?.stock?.latest
            const points = row?.intraday?.points.map((p) => p.price) ?? []
            const refValue = row?.intraday?.prev_close
            const name = row?.stock?.name ?? ticker

            return (
              <li key={ticker} className="surface relative min-w-0 transition-[filter] hover:brightness-115">
                <Link href={`/stock/${ticker}`} className="block rounded-2xl px-4 py-3.5 outline-none focus-visible:outline-2 focus-visible:outline-ring">
                  <span className="block truncate pr-7 text-[0.9375rem] font-semibold text-zinc-100">{name}</span>
                  <span className="block text-[0.8125rem] tabular-nums text-zinc-400">{ticker}</span>
                  {loading && !row ? <Skeleton className="mt-2 h-28 bg-zinc-800" /> : <>
                    <span className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="text-[1.375rem] font-semibold leading-8 tracking-[-0.02em] tabular-nums text-white">{latest ? latest.price.toLocaleString() : "—"}</span>
                      {latest && <span className={`rounded-md px-1.5 py-0.5 text-[0.8125rem] font-medium tabular-nums ${changeTone(latest.change)}`}>{formatChange(latest.change, latest.change_pct)}</span>}
                    </span>
                    <span className="mt-3 block h-12">{refValue != null && points.length > 1 && <Sparkline points={points} refValue={refValue} />}</span>
                  </>}
                </Link>
                <button
                  type="button"
                  onClick={() => { const ok = removeFromWatchlist(ticker); setSaveError(!ok); if (ok) setRemoved({ ticker, name }) }}
                  aria-label={`移除 ${name}`}
                  className="absolute right-0.5 top-0.5 flex size-11 items-center justify-center rounded-lg text-zinc-500 hover:text-white"
                >
                  <X size={14} />
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {tickers.length > 0 && <p className="px-1 text-[0.8125rem] text-zinc-400">走勢是今天的分時，虛線是平盤。清單只存在這個瀏覽器，可以到<button type="button" onClick={() => openSettings("watchlist")} className="text-sky-400 hover:underline">設定</button>備份。</p>}
    </div>
  )
}
