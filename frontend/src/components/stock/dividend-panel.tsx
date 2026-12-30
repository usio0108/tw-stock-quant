"use client"

import { useEffect, useState } from "react"
import { Term } from "@/components/info-popover"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { DividendHistory, DividendRecord } from "@/lib/types"
import { HELP } from "@/lib/help"
import { formatDate } from "@/lib/utils"

const FIRST = 8 // 季配息的公司五年有 20 筆，先列最近的

function exDates({ ex_cash_date: cash, ex_stock_date: stock, status }: DividendRecord) {
  if (!cash && !stock) return status ? `${status}，除權息日未取得` : "—"
  if (cash && stock && cash !== stock) return `息 ${formatDate(cash)}／權 ${formatDate(stock)}`
  return formatDate((cash ?? stock)!)
}

function perShare(value: number) {
  return value.toLocaleString("zh-TW", { minimumFractionDigits: 2, maximumFractionDigits: 4 })
}

export function DividendPanel({ ticker }: { ticker: string }) {
  const [data, setData] = useState<DividendHistory | null>(null)
  const [error, setError] = useState(false)
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    const ctrl = new AbortController()
    fetch(`/api/stock/${ticker}/dividends`, { signal: ctrl.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error("unavailable")
        const json: DividendHistory = await res.json()
        if (!ctrl.signal.aborted) setData(json)
      })
      .catch(() => { if (!ctrl.signal.aborted) setError(true) })
    return () => ctrl.abort()
  }, [ticker])

  return (
    <section aria-labelledby="dividend-heading" className="surface p-4">
      <h3 id="dividend-heading" className="font-medium text-zinc-100"><Term help={HELP.dividends} className="text-base text-zinc-100">股利紀錄（近五年）</Term></h3>
      <p className="my-2 text-[0.8125rem] leading-relaxed text-zinc-400">
        除息日前一個交易日收盤仍持有才領得到。除息當天股價會先扣掉股利，領股利不等於多賺。
      </p>
      {data?.partial && <p role="status" className="my-2 text-xs text-amber-400">部分股利來源暫時無回應，紀錄可能不完整。</p>}
      {error ? <p role="alert" className="text-sm text-zinc-400">暫時無法載入股利紀錄。</p>
        : !data ? <p role="status" className="text-sm text-zinc-400">正在載入股利紀錄…</p>
        : !data.records.length ? <p className="text-sm text-zinc-400">{data.partial ? "這次沒有取得股利紀錄。" : "近五年沒有配發股利的紀錄。"}</p>
        : <Table>
          <TableHeader><TableRow className="border-zinc-800">
            <TableHead>所屬期間</TableHead><TableHead className="text-right">現金（元／股）</TableHead>
            <TableHead className="text-right">股票（元／股）</TableHead><TableHead>除權息日</TableHead><TableHead>現金發放日</TableHead>
          </TableRow></TableHeader>
          <TableBody>{(showAll ? data.records : data.records.slice(0, FIRST)).map((row, i) => <TableRow key={`${row.period}-${i}`} className="border-zinc-800">
            <TableCell className="text-zinc-300">{row.period}</TableCell>
            <TableCell className="text-right tabular-nums">{row.cash ? perShare(row.cash) : "—"}</TableCell>
            <TableCell className="text-right tabular-nums">{row.stock ? perShare(row.stock) : "—"}</TableCell>
            <TableCell className={`tabular-nums ${row.status ? "text-amber-300" : "text-zinc-300"}`}>{exDates(row)}</TableCell>
            <TableCell className="tabular-nums text-zinc-300">{row.cash_payment_date ? formatDate(row.cash_payment_date) : "—"}</TableCell>
          </TableRow>)}</TableBody>
        </Table>}
      {data && data.records.length > FIRST && !showAll && <Button variant="outline" className="mt-3 h-11 border-zinc-700 px-4" onClick={() => setShowAll(true)}>顯示全部 {data.records.length} 筆</Button>}
      <p className="mt-2 text-[0.8125rem] leading-relaxed text-zinc-400">股票股利 1 元代表每張配 100 股（面額 10 元的公司）。尚無除權息日的列是決議金額，實際每股金額可能因股數變動而調整。</p>
    </section>
  )
}
