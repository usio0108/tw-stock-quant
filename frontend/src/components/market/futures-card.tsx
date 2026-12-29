"use client"

import { useEffect, useState } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { StatCard } from "@/components/stat-card"
import type { FuturesData } from "@/lib/types"
import { changeColor, formatDate } from "@/lib/utils"

export function FuturesCard() {
  const [data, setData] = useState<FuturesData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch("/api/market/futures")
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok) throw new Error(json.error ?? "Unknown error")
        setData(json)
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Failed to load data"))
  }, [])

  if (error) {
    return (
      <div className="flex items-center justify-center h-24 text-sm text-muted-foreground">
        暫時無法載入期貨資料（資料服務可能未啟動）
      </div>
    )
  }

  if (!data) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-24 bg-zinc-900" />)}
      </div>
    )
  }

  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">
        期交所盤後資料 {formatDate(data.date)}，不含夜盤；近月契約 {data.contract_month}
        {data.foreign_oi_date && data.foreign_oi_date !== data.date && `；外資未平倉為 ${formatDate(data.foreign_oi_date)}`}
      </p>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <StatCard
          label="台指期（近月）"
          value={data.tx_price.toLocaleString()}
          sub={data.tx_change == null ? "漲跌無資料" : `${data.tx_change > 0 ? "+" : ""}${data.tx_change}`}
          valueClassName={changeColor(data.tx_change)}
          hint="期貨價格反映市場對未來的預期，常比現貨更早反應消息"
        />
        <StatCard
          label="正逆價差"
          value={data.basis == null ? "—" : `${data.basis > 0 ? "+" : ""}${data.basis}`}
          valueClassName={changeColor(data.basis)}
          hint="期貨收盤 − 同一天加權指數收盤；除息旺季的逆價差多半反映股利，不一定是看空"
        />
        <StatCard
          label="外資台指期淨未平倉"
          value={data.foreign_oi == null ? "—" : `${data.foreign_oi > 0 ? "+" : ""}${data.foreign_oi.toLocaleString()} 口`}
          valueClassName={changeColor(data.foreign_oi)}
          hint="負數代表空單較多。外資常用空單替手上的股票避險，負數不等於看壞大盤，看變化比看正負有用"
        />
      </div>
    </div>
  )
}
