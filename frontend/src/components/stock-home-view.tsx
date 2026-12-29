"use client"

import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Skeleton } from "@/components/ui/skeleton"
import { TickerSearch } from "@/components/ticker-search"
import { changeColor, formatDate } from "@/lib/utils"
import type { MarketRankings, RankedItem } from "@/lib/types"

function RankRow({ item }: { item: RankedItem }) {
  return (
    <Link
      href={`/stock/${item.ticker}`}
      className="flex items-center justify-between gap-3 min-h-11 rounded-lg px-2 hover:bg-white/5 transition-colors"
    >
      <span className="text-sm text-zinc-200 truncate">
        <span className="text-muted-foreground mr-1.5">{item.ticker}</span>
        {item.name}
      </span>
      <span className={`text-sm font-medium tabular-nums shrink-0 ${changeColor(item.value)}`}>
        {item.value > 0 ? "+" : ""}
        {item.value.toLocaleString()}
        {item.unit}
      </span>
    </Link>
  )
}

export function StockHomeView() {
  const router = useRouter()
  const [rankings, setRankings] = useState<MarketRankings | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    fetch("/api/market/rankings")
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok) throw new Error()
        setRankings(json)
      })
      .catch(() => setError(true))
  }, [])

  return (
    <div className="mx-auto max-w-4xl space-y-5 px-4 py-4 md:px-6">
      <div>
        <h1 className="text-xl font-semibold text-white">個股分析</h1>
        <p className="mt-1 text-sm text-zinc-400">輸入代碼或名稱查個股，或從下面排行榜點進去</p>
      </div>

      {/* 搜尋 */}
      <div className="max-w-md">
        <TickerSearch onSelect={(t) => router.push(`/stock/${t}`)} />
      </div>

      {/* 排行榜 */}
      <div>
        <div className="flex items-center gap-2 mb-3">
          <p className="text-sm font-medium text-zinc-200">漲跌幅前五名</p>
          {rankings && <span className="text-xs text-muted-foreground">{formatDate(rankings.date)} 收盤，{rankings.markets.join("、")}</span>}
        </div>

        {error ? (
          <div className="flex items-center justify-center h-24 text-sm text-muted-foreground">
            暫時無法載入排行榜（資料服務可能未啟動）
          </div>
        ) : !rankings ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {[0, 1].map((i) => (
              <div key={i} className="space-y-2">
                {[...Array(5)].map((_, j) => (
                  <Skeleton key={j} className="h-9 w-full bg-zinc-900" />
                ))}
              </div>
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="surface p-4 pb-2">
              <p className="mb-1 px-2 text-[0.8125rem] text-zinc-400">漲幅排行</p>
              <div>
                {rankings.gainers.slice(0, 5).map((item) => (
                  <RankRow key={item.ticker} item={item} />
                ))}
              </div>
            </div>
            <div className="surface p-4 pb-2">
              <p className="mb-1 px-2 text-[0.8125rem] text-zinc-400">跌幅排行</p>
              <div>
                {rankings.losers.slice(0, 5).map((item) => (
                  <RankRow key={item.ticker} item={item} />
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
