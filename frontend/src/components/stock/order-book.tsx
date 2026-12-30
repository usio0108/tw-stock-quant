"use client"

import { LoadError, Panel } from "@/components/panel"
import { Skeleton } from "@/components/ui/skeleton"
import type { OrderBookData } from "@/lib/types"
import { HELP } from "@/lib/help"
import { useApi } from "@/lib/use-api"

export function OrderBook({ ticker, refreshKey }: { ticker: string; refreshKey: number }) {
  const { data, failed, retry } = useApi<OrderBookData>(`/api/stock/${ticker}/orderbook`, refreshKey)
  const empty = data && !data.asks.length && !data.bids.length
  const maxVol = Math.max(1, ...(data ? [...data.asks, ...data.bids].map((level) => level.volume) : []))

  return (
    <Panel title="五檔報價" help={HELP.orderBook} note={data?.is_close && !empty ? "已收盤，最後掛單" : undefined} updated={data?.quoted_at}>
      {/* 舊掛單會誤導，更新失敗就不顯示 */}
      {failed ? <LoadError what="五檔報價" retry={retry} />
        : !data ? <Skeleton className="m-4 h-64 bg-zinc-800" />
        : empty ? <p className="px-4 py-6 text-sm text-zinc-400">非交易時段，目前沒有掛單</p>
        : (
          <div className="space-y-1 px-4 pb-4 pt-2 text-sm">
            {data.is_trial && <p className="text-[0.8125rem] text-amber-300">試撮中：價量是模擬撮合，尚未成交</p>}
            <div className="flex justify-between text-[0.8125rem] text-zinc-400"><span>想賣的價格</span><span>張數</span></div>
            {[...data.asks].reverse().map((level, i) => <Level key={`ask-${i}`} {...level} maxVol={maxVol} side="ask" />)}
            <div className="flex justify-between border-t border-white/10 pt-2 text-[0.8125rem] text-zinc-400"><span>想買的價格</span><span>張數</span></div>
            {data.bids.map((level, i) => <Level key={`bid-${i}`} {...level} maxVol={maxVol} side="bid" />)}
          </div>
        )}
    </Panel>
  )
}

// 台股慣例紅漲綠跌：委買（買方掛單，撐住股價）用紅、委賣（賣方掛單，壓低股價）用綠
function Level({ price, volume, maxVol, side }: { price: number | null; volume: number; maxVol: number; side: "ask" | "bid" }) {
  const bid = side === "bid"
  return (
    <div className="relative flex h-7 items-center justify-between overflow-hidden rounded-md px-2 tabular-nums">
      <div className={`absolute inset-y-0 right-0 ${bid ? "bg-red-400/15" : "bg-emerald-400/15"}`} style={{ width: `${Math.round((volume / maxVol) * 100)}%` }} />
      <span className={`relative font-medium ${bid ? "text-red-400" : "text-emerald-400"}`}>{price?.toFixed(2) ?? "市價"}</span>
      <span className="relative text-zinc-200">{volume.toLocaleString()}</span>
    </div>
  )
}
