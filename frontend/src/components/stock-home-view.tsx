"use client"

import { Fragment, useEffect, useState, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { LoadError, Panel } from "@/components/panel"
import { TickerSearch } from "@/components/ticker-search"
import { Skeleton } from "@/components/ui/skeleton"
import { buildCandidates, selectCandidates } from "@/lib/candidates"
import { HELP } from "@/lib/help"
import { clearRecent, readRecent, type RecentStock } from "@/lib/recent"
import type { HomeCard } from "@/lib/settings"
import { openSettings } from "@/lib/settings-dialog"
import { institutionalStreaks, marginSurges } from "@/lib/stock-lists"
import type { ChipSignals, FundamentalScan, MarketRankings, RankedItem, StockData, TechnicalScan } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { changeColor, cn } from "@/lib/utils"
import { useWatchlist } from "@/lib/watchlist"

const TOP = 5
const NOT_READY = "資料還沒同步，每天凌晨更新後會出現。"
const percent = (value: number | null) => (value == null ? "漲跌無資料" : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`)

export function StockHomeView({ cards }: { cards: HomeCard[] }) {
  const router = useRouter()
  const watchlist = useWatchlist()
  const [recent, setRecent] = useState<RecentStock[]>([])
  const [falling, setFalling] = useState(false)
  const rankings = useApi<MarketRankings>("/api/market/rankings")
  const chip = useApi<ChipSignals>("/api/screening/chip")
  const technical = useApi<TechnicalScan>("/api/screening/technical")
  const fundamental = useApi<FundamentalScan>("/api/screening/fundamental")

  useEffect(() => setRecent(readRecent()), [])

  const markets = rankings.data && `${rankings.data.markets.join("、")}收盤`
  const scans = {
    data: technical.data && fundamental.data,
    failed: technical.failed || fundamental.failed,
    retry: () => { technical.retry(); fundamental.retry() },
  }
  const scanned = Boolean(technical.data?.as_of && fundamental.data?.scanned_at)
  const picks = !scanned ? null : selectCandidates(buildCandidates(technical.data, fundamental.data, null),
    { view: "both", query: "", industry: "", chipOnly: false, minTurnover: 0, sort: "turnover", desc: true })
  const ranked = (items: RankedItem[] | undefined, color?: boolean) => items?.slice(0, TOP).map((item) => (
    <StockRow key={item.ticker} {...item} className={color ? changeColor(item.value) : undefined}>
      {color ? percent(item.value) : `${item.value.toFixed(1)} 億`}
    </StockRow>
  ))

  const content: Record<HomeCard, ReactNode> = {
    watchlist: (
      <ListCard title="自選股" more={["看全部", "/watchlist"]} empty="還沒有自選股。打開任何一檔，點名稱旁的星星就會加進來。"
        rows={watchlist.slice(0, TOP).map((ticker) => <WatchRow key={ticker} ticker={ticker} />)} />
    ),
    volume: (
      <ListCard title="成交值排行" help={HELP.volumeLeaders} note={markets} updated={rankings.data?.date} source={rankings} more={["看排行榜", "/market#rankings"]}
        rows={ranked(rankings.data?.volume_leaders)} />
    ),
    movers: (
      <ListCard title={falling ? "跌幅排行" : "漲幅排行"} help={HELP.movers} note={markets} updated={rankings.data?.date} source={rankings} more={["看排行榜", "/market#rankings"]}
        action={<button type="button" onClick={() => setFalling(!falling)} className="h-9 rounded-lg border border-zinc-700 px-3 text-[0.8125rem] text-zinc-200 hover:bg-zinc-800 max-md:h-11">改看{falling ? "漲幅" : "跌幅"}</button>}
        rows={ranked(falling ? rankings.data?.losers : rankings.data?.gainers, true)} />
    ),
    streaks: (
      <ListCard title="法人連買" help={HELP.streaks} note="外資或投信" updated={chip.data?.as_of} source={chip} empty={chip.data?.as_of ? "目前沒有連續買超的股票。" : NOT_READY}
        footnote="過去五年只比平均好 0.1–0.3%，不夠付成本"
        rows={chip.data && institutionalStreaks(chip.data).slice(0, TOP).map(({ ticker, name, signal }) => (
          <StockRow key={ticker} ticker={ticker} name={name} className="text-red-400" sub={signal.share != null ? `占股本 ${(signal.share * 100).toFixed(2)}%` : undefined}>{signal.label}</StockRow>
        ))} />
    ),
    picks: (
      <ListCard title="今日選股" help={HELP.picks} note={picks ? `兩面都符合 ${picks.length} 檔` : undefined} updated={technical.data?.as_of} source={scans} more={["看選股", "/screening"]}
        empty={scanned ? "最近一次掃描，沒有技術面和基本面都符合的股票。" : NOT_READY}
        rows={picks?.slice(0, TOP).map((stock) => (
          <StockRow key={stock.ticker} ticker={stock.ticker} name={stock.name} sub={`ROE ${stock.fund!.roe.toFixed(1)}%`}>{stock.tech!.close.toLocaleString()} 元</StockRow>
        ))} />
    ),
    margin: (
      <ListCard title="融資大增" help={HELP.marginSurge} note="5 日增逾 10%"
        updated={chip.data?.as_of} source={chip} empty={chip.data?.as_of ? "目前沒有融資大增的股票。" : NOT_READY} footnote="只是觀察：過去五年，這些股票之後沒有比較差"
        rows={chip.data && marginSurges(chip.data).slice(0, TOP).map(({ ticker, name, signal }) => (
          <StockRow key={ticker} ticker={ticker} name={name}>{signal.label}</StockRow>
        ))} />
    ),
  }

  return (
    <div className="mx-auto max-w-[80rem] space-y-4 px-4 py-4 md:px-6">
      <div className="space-y-3">
        <h1 className="flex h-9 items-center text-xl font-semibold text-white">個股分析</h1>
        <div className="max-w-lg"><TickerSearch onSelect={(t) => router.push(`/stock/${encodeURIComponent(t)}`)} /></div>
        {recent.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[0.8125rem] text-zinc-400">最近看過</span>
            {recent.map((stock) => (
              <Link key={stock.ticker} href={`/stock/${stock.ticker}`} className="surface flex h-9 items-center gap-1.5 rounded-full px-3.5 text-sm text-zinc-100 hover:brightness-125 max-md:h-11">
                {stock.name}{stock.name !== stock.ticker && <span className="text-[0.8125rem] tabular-nums text-zinc-400">{stock.ticker}</span>}
              </Link>
            ))}
            <button type="button" onClick={() => { clearRecent(); setRecent([]) }} className="h-9 rounded-lg px-2 text-[0.8125rem] text-zinc-400 hover:text-white max-md:h-11">清除</button>
          </div>
        )}
      </div>

      {cards.length === 0
        ? <p className="surface px-4 py-10 text-center text-sm text-zinc-300">卡片都隱藏了，可以到<button type="button" onClick={() => openSettings("stock")} className="text-sky-400 hover:underline">設定</button>打開。</p>
        : <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{cards.map((id) => <Fragment key={id}>{content[id]}</Fragment>)}</div>}
      <p className="px-1 text-[0.8125rem] text-zinc-400">這些名單只是找股票的起點，不是買進建議。</p>
    </div>
  )
}

function ListCard({ title, help, note, updated, source, rows, empty = "目前沒有資料。", footnote, more, action }: {
  title: ReactNode; help?: string; note?: string | null; updated?: string | null; source?: { data: unknown; failed: boolean; retry: () => void }
  rows: ReactNode[] | null | undefined; empty?: string; footnote?: string; more?: [string, string]; action?: ReactNode
}) {
  return (
    <Panel title={title} help={help} note={note} updated={updated} className="flex flex-col">
      <div className="flex-1 px-2 pt-1">
        {rows?.length ? rows
          : source && !source.data ? (source.failed ? <LoadError what="這份名單" retry={source.retry} /> : <Skeleton className="m-2 h-48 bg-zinc-800" />)
          : <p className="px-2 py-4 text-sm leading-relaxed text-zinc-400">{empty}</p>}
      </div>
      <div className="flex min-h-11 items-center justify-between gap-2 px-4 pb-1.5">
        {footnote && <span className="text-[0.8125rem] text-zinc-400">{footnote}</span>}
        {more && <Link href={more[1]} className="flex h-9 items-center text-[0.8125rem] text-sky-400 hover:text-sky-300 max-md:h-11">{more[0]}</Link>}
        {action}
      </div>
    </Panel>
  )
}

function StockRow({ ticker, name, sub, className, children }: { ticker: string; name: string; sub?: string; className?: string; children: ReactNode }) {
  return (
    <Link href={`/stock/${ticker}`} className="flex min-h-11 items-center justify-between gap-3 rounded-lg px-2 text-sm hover:bg-white/5">
      <span className="min-w-0 truncate text-zinc-100">{name}{name !== ticker && <span className="ml-2 text-[0.8125rem] tabular-nums text-zinc-400">{ticker}</span>}</span>
      <span className="shrink-0 text-right tabular-nums">
        {sub && <span className="mr-2 text-[0.8125rem] text-zinc-400">{sub}</span>}
        <span className={cn("font-medium text-zinc-100", className)}>{children}</span>
      </span>
    </Link>
  )
}

function WatchRow({ ticker }: { ticker: string }) {
  const { data, failed } = useApi<StockData>(`/api/stock/${ticker}?period=1mo&interval=1d`)
  const latest = data?.latest
  if (latest && data.source_status === "cache_only") {
    // 報價來源沒回應，是庫存的最後一筆，不能當成今天的價格
    return <StockRow ticker={ticker} name={data.name ?? ticker} className="text-amber-300" sub={`${String(data.candles.at(-1)?.time ?? "").slice(5).replace("-", "/")} 收盤`}>{latest.price.toLocaleString()}</StockRow>
  }
  return (
    <StockRow ticker={ticker} name={data?.name ?? ticker} className={latest && changeColor(latest.change)} sub={latest?.price.toLocaleString()}>
      {latest ? percent(latest.change_pct) : failed ? "暫時取不到" : "…"}
    </StockRow>
  )
}
