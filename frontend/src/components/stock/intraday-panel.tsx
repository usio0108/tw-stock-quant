"use client"

import { Panel } from "@/components/panel"
import { Skeleton } from "@/components/ui/skeleton"
import { IntradayChart } from "@/components/charts/intraday-chart"
import type { IntradaySeries } from "@/lib/types"
import { HELP } from "@/lib/help"
import { useApi } from "@/lib/use-api"

export function IntradayPanel({ ticker, refreshKey }: { ticker: string; refreshKey: number }) {
  const { data, failed } = useApi<IntradaySeries>(`/api/stock/${ticker}/intraday`, refreshKey)
  const lastPoint = data?.points.at(-1)
  // 點的時間是台北壁鐘，去掉時區標記後照原樣顯示
  const updated = lastPoint && new Date(lastPoint.time * 1000).toISOString().slice(0, 19)

  return (
    <Panel title="今日走勢" help={HELP.stockIntraday} updated={updated}>
      <div className="p-3">
        {!data ? (failed
          ? <div className="flex h-50 items-center justify-center px-4 text-center text-sm text-zinc-400">暫時無法載入分時走勢（非交易時段可能沒有今日資料）</div>
          : <Skeleton className="h-100 w-full bg-zinc-800" />)
        : <>
          {failed && <p role="status" className="mb-2 text-[0.8125rem] text-amber-300">更新失敗，顯示上次成功的資料</p>}
          <IntradayChart data={data} />
          <p className="mt-2 text-[0.8125rem] text-zinc-400">橘線是累計成交均價；灰色虛線是平盤（當日參考價）{data.prev_close == null && "；目前取不到參考價，不畫平盤線"}</p>
        </>}
      </div>
    </Panel>
  )
}
