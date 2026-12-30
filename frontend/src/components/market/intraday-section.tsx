"use client"

import { useEffect, useState } from "react"
import { Panel } from "@/components/panel"
import { Skeleton } from "@/components/ui/skeleton"
import { IntradayChart } from "@/components/charts/intraday-chart"
import type { IntradaySeries } from "@/lib/types"
import { HELP } from "@/lib/help"

export function MarketIntradaySection({ refreshKey }: { refreshKey: number }) {
  const [data, setData] = useState<IntradaySeries | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    fetch("/api/market/intraday", { signal: ctrl.signal })
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok || json.error) throw new Error(json.error ?? "Unknown error")
        setError(null)
        setData(json)
      })
      .catch((e: unknown) => {
        if (e instanceof Error && e.name === "AbortError") return
        setError(e instanceof Error ? e.message : "Failed to load data")
      })
    return () => ctrl.abort()
  }, [refreshKey])

  const lastPoint = data?.points.at(-1)
  // 點的時間是台北壁鐘，去掉時區標記後照原樣顯示
  const updated = lastPoint && new Date(lastPoint.time * 1000).toISOString().slice(0, 19)
  return (
    <Panel id="intraday" title="加權指數走勢" help={HELP.indexIntraday} note="今日分時" updated={updated}>
      <div className="p-3">
        {error && !data && <div className="flex h-50 items-center justify-center text-sm text-zinc-400">暫時無法載入分時走勢（非交易時段可能沒有今日資料）</div>}
        {!error && !data && <Skeleton className="h-100 w-full bg-zinc-800" />}
        {data && <>
          {error && <p role="status" className="mb-2 text-[0.8125rem] text-amber-300">更新失敗，顯示上次成功的資料</p>}
          <IntradayChart data={data} />
          <p className="mt-2 text-[0.8125rem] text-zinc-400">灰色虛線是昨天收盤；下方柱狀是每分鐘成交金額，最後一根是收盤集合競價，通常特別高</p>
        </>}
      </div>
    </Panel>
  )
}
