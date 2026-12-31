"use client"

import type { ReactNode } from "react"
import Link from "next/link"
import { ChevronDown } from "lucide-react"
import { MarketContextCard } from "@/components/market-context"
import { LoadError, Panel, StaleNote } from "@/components/panel"
import { Skeleton } from "@/components/ui/skeleton"
import { HELP } from "@/lib/help"
import type { BuyRecommendation, Recommendations, SellRecommendation } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { cn } from "@/lib/utils"

const range = ([low, high]: [number, number]) => low === high ? `${low}` : `${low}–${high}`

export function ScreeningView() {
  const { data, failed, retry } = useApi<Recommendations>("/api/screening")
  const list = (rows: ReactNode[] | undefined, empty: string) =>
    !data ? (failed ? <LoadError what="今天的推薦" retry={retry} /> : <Skeleton className="m-4 h-40 bg-zinc-800" />)
      : !data.as_of ? <p className="px-4 py-8 text-sm text-zinc-400">資料還沒準備好，每天凌晨更新後會自動產生。</p>
      : rows?.length ? <ul className="mt-2 divide-y divide-white/6 border-t border-white/6">{rows}</ul>
      : <p className="px-4 py-8 text-sm text-zinc-300">{empty}</p>
  const count = (rows: unknown[] | undefined) => data?.as_of && `${rows!.length} 檔`

  return (
    <div className="mx-auto max-w-[80rem] space-y-3 px-4 py-4 md:px-6">
      <h1 className="flex h-9 items-center text-xl font-semibold text-white">每日選股</h1>
      <MarketContextCard />
      {failed && data && <StaleNote className="px-1" />}
      <Panel title="推薦買進" help={HELP.picks} note={count(data?.buys)} updated={data?.as_of}>
        {list(data?.buys.map((stock, i) => <BuyRow key={stock.ticker} rank={i + 1} stock={stock} />), "今天沒有股票同時符合技術面與基本面。")}
        <Rules />
      </Panel>
      <Panel title="推薦賣出" help={HELP.sells} note={count(data?.sells)} updated={data?.as_of}>
        {list(data?.sells.map((stock) => <SellRow key={stock.ticker} stock={stock} />), "以前推薦過的股票，今天沒有剛跌破 20 日均線的。")}
      </Panel>
    </div>
  )
}

function Row({ rank, stock, sub, figures, children }: {
  rank?: number; stock: { ticker: string; name: string }; sub: string; figures: [string, string][]; children: ReactNode
}) {
  return (
    <li className="grid gap-x-6 gap-y-2 px-4 py-3 md:grid-cols-[13rem_1fr_auto] md:items-center">
      <Link href={`/stock/${stock.ticker}`} className="flex items-baseline gap-3 hover:underline">
        {rank && <span className="w-5 shrink-0 text-right text-sm tabular-nums text-zinc-400">{rank}</span>}
        <span className="min-w-0">
          <span className="font-medium text-zinc-100">{stock.name}</span>
          <span className="block text-[0.8125rem] tabular-nums text-zinc-400">{sub}</span>
        </span>
      </Link>
      <div className="min-w-0 space-y-0.5 text-[0.8125rem] leading-relaxed text-zinc-300">{children}</div>
      <dl className="flex gap-6 text-sm">
        {figures.map(([label, value]) => (
          <div key={label} className="md:min-w-20 md:text-right">
            <dt className="text-[0.8125rem] text-zinc-400">{label}</dt>
            <dd className="tabular-nums text-zinc-100">{value}</dd>
          </div>
        ))}
      </dl>
    </li>
  )
}

function Reason({ label, children }: { label: string; children: ReactNode }) {
  return <p><span className="mr-2 text-zinc-400">{label}</span>{children}</p>
}

function BuyRow({ rank, stock }: { rank: number; stock: BuyRecommendation }) {
  return (
    <Row rank={rank} stock={stock} sub={`${stock.ticker}・${stock.industry ?? "未分類"}`}
      figures={[["技術分數", `${stock.score}`], ["收盤", stock.close.toLocaleString()], ["最高買到", stock.max_price.toLocaleString()]]}>
      <Reason label="技術面">均線多頭排列，成交量是前 5 日的 {stock.volume_ratio.toFixed(1)} 倍{stock.rsi != null && `，RSI ${stock.rsi.toFixed(0)}`}</Reason>
      <Reason label="基本面">ROE {stock.roe.toFixed(1)}%，近三月營收年增 {stock.revenue_yoy.map((yoy) => `${yoy.toFixed(0)}%`).join("、")}，F-score {range(stock.f_score)}</Reason>
      <Reason label="籌碼面">
        {!stock.chip ? "沒有資料" : stock.chip.length === 0 ? "沒有特別的訊號" : stock.chip.map((signal, i) => (
          <span key={signal.id}>{i > 0 && "、"}<span className={cn(signal.positive && "text-red-400")}>{signal.label}</span></span>
        ))}
      </Reason>
    </Row>
  )
}

function SellRow({ stock }: { stock: SellRecommendation }) {
  return (
    <Row stock={stock} sub={stock.ticker} figures={[["收盤", stock.close.toLocaleString()], ["20 日均線", stock.sma20.toLocaleString()]]}>
      收盤跌破 20 日均線；{stock.recommended_on.replaceAll("-", "/")} 開始推薦買進
    </Row>
  )
}

function Rules() {
  return (
    <details className="group border-t border-white/6">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-1 px-4 text-[0.8125rem] text-zinc-400 hover:text-zinc-200 [&::-webkit-details-marker]:hidden">
        怎麼選出來的？還沒證明有效<ChevronDown size={14} aria-hidden="true" className="transition-transform group-open:rotate-180" />
      </summary>
      <div className="max-w-[75ch] space-y-2 px-4 pb-4 text-[0.8125rem] leading-relaxed text-zinc-400">
        <p><strong className="font-medium text-zinc-200">買進：</strong>技術面與基本面都要合格，技術分數高的排前面，同分時成交值大的優先。籌碼面只供參考，不影響排名。</p>
        <p><strong className="font-medium text-zinc-200">技術面四項：</strong>收盤 &gt; SMA20 &gt; SMA60；MACD 大於 0 或剛金叉；RSI 在 40–70 或 KD 剛金叉；成交量超過前 5 日均量 1.5 倍。</p>
        <p><strong className="font-medium text-zinc-200">基本面四項：</strong>最近四季都賺錢；近四季 ROE 超過 12%；最近三個月營收都比去年同月成長；年度 F-score 至少 6 分（滿分 9）。金融業不適用 F-score，不會出現，不代表體質不好。</p>
        <p><strong className="font-medium text-zinc-200">最高買到：</strong>收盤價加 2%，開盤漲超過就不追。</p>
        <p><strong className="font-medium text-zinc-200">賣出：</strong>以前推薦買進的股票，收盤跌破 20 日均線時列出一次。停損要看你的買進成本，這裡不會提醒。</p>
        <p>用過去五年資料驗證，技術面符合的股票之後一個月內沒有明顯贏過其他股票；營收連 3 個月成長的股票平均多漲約 1.2%，扣掉成本剩一半，而且多數股票沒有贏過平均。其他基本面條件和整份名單還沒驗證。技術分數不是勝率。</p>
      </div>
    </details>
  )
}
