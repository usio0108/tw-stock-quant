"use client"

import { useEffect, useState } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Panel } from "@/components/panel"
import { StatCard } from "@/components/stat-card"
import type { StockChipData } from "@/lib/types"
import { HELP } from "@/lib/help"
import { changeColor, formatDate } from "@/lib/utils"

function fmtSigned(n: number) {
  const sign = n > 0 ? "+" : ""
  return `${sign}${n.toLocaleString()}`
}

export function ChipTab({ ticker }: { ticker: string }) {
  const [data, setData] = useState<StockChipData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    setLoading(true)
    setData(null)
    setError(null)
    fetch(`/api/stock/${ticker}/chip`, { signal: ctrl.signal })
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok) throw new Error(json.error ?? "Unknown error")
        setData(json)
      })
      .catch((e: unknown) => {
        if (e instanceof Error && e.name === "AbortError") return
        setError(e instanceof Error ? e.message : "Failed to load data")
      })
      .finally(() => setLoading(false))
    return () => ctrl.abort()
  }, [ticker])

  if (error) {
    return (
      <div className="flex items-center justify-center h-24 text-sm text-muted-foreground">
        暫時無法載入籌碼面資料（資料服務可能未啟動）
      </div>
    )
  }

  if (loading || !data) {
    return (
      <div className="grid sm:grid-cols-3 gap-3">
        {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)}
      </div>
    )
  }

  const margin = data.margin
  return (
    <div className="space-y-3">
      {data.partial && <p role="status" className="text-xs text-amber-400">部分來源暫時取不到，顯示「—」的項目可能稍後會恢復。</p>}
      <div className="grid sm:grid-cols-3 gap-3">
        <StatCard
          label="融資餘額"
          help={HELP.margin}
          value={margin ? `${margin.margin_balance.toLocaleString()} 張` : "—"}
          change={margin ? { text: fmtSigned(margin.margin_balance_change), value: margin.margin_balance_change } : undefined}
          updated={margin?.date}
          hint={margin ? "借錢買股、還沒還的張數；下跌時可能被迫賣出" : "沒有資料；這檔股票可能不能融資融券"}
        />
        <StatCard
          label="融券餘額"
          help={HELP.short}
          value={margin ? `${margin.short_balance.toLocaleString()} 張` : "—"}
          change={margin ? { text: fmtSigned(margin.short_balance_change), value: margin.short_balance_change } : undefined}
          updated={margin?.date}
          hint="借股票來放空，餘額大增代表有人看空；回補時反而會推升股價"
        />
        <StatCard
          label="千張大戶持股比例"
          help={HELP.bigHolder}
          value={data.big_holder ? `${data.big_holder.ratio.toFixed(2)}%` : "—"}
          updated={data.big_holder?.date}
          hint="比例高代表籌碼集中，每週更新"
        />
      </div>

      <Panel title="三大法人買賣超" help={HELP.institutional} note="近 5 個交易日，單位張">
        <div className="px-2 pb-4">
        <Table>
          <TableHeader>
            <TableRow className="border-zinc-800 hover:bg-transparent">
              <TableHead className="text-zinc-400">日期</TableHead>
              <TableHead className="text-zinc-400 text-right">外資</TableHead>
              <TableHead className="text-zinc-400 text-right">投信</TableHead>
              <TableHead className="text-zinc-400 text-right">自營商</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.institutional.map((row) => (
              <TableRow key={row.date} className="border-zinc-800 hover:bg-zinc-900">
                <TableCell className="text-zinc-200">{formatDate(row.date)}</TableCell>
                <TableCell className={`text-right tabular-nums ${changeColor(row.foreign)}`}>
                  {fmtSigned(row.foreign)}
                </TableCell>
                <TableCell className={`text-right tabular-nums ${changeColor(row.trust)}`}>
                  {fmtSigned(row.trust)}
                </TableCell>
                <TableCell className={`text-right tabular-nums ${changeColor(row.dealer)}`}>
                  {fmtSigned(row.dealer)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="mt-3 px-2 text-[0.8125rem] text-zinc-400">外資資金量體最大，連續買超或賣超比單日數字有參考價值；這裡的外資不含外資自營商</p>
        </div>
      </Panel>
    </div>
  )
}
