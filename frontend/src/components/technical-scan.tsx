"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Skeleton } from "@/components/ui/skeleton"
import { UpdatedAt } from "@/components/updated-at"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ChipCell } from "@/components/chip-signals"
import { FundamentalScanSection } from "@/components/fundamental-scan"
import type { ChipSignals, FundamentalScan, FundamentalScanStatus, TechnicalScan } from "@/lib/types"

const FUNDAMENTAL_LABEL: Record<FundamentalScanStatus, string> = { passed: "合格", failed: "不合格", unknown: "無法判定" }

export function MarketScans() {
  const [data, setData] = useState<TechnicalScan | null>(null)
  const [failed, setFailed] = useState(false)
  const [fundamental, setFundamental] = useState<FundamentalScan | null>(null)
  const [fundamentalFailed, setFundamentalFailed] = useState(false)
  const [chip, setChip] = useState<ChipSignals | null>(null)

  useEffect(() => {
    fetch("/api/screening/technical")
      .then(async (res) => {
        if (!res.ok) throw new Error()
        setData(await res.json())
      })
      .catch(() => setFailed(true))
    fetch("/api/screening/fundamental")
      .then(async (res) => {
        if (!res.ok) throw new Error()
        setFundamental(await res.json())
      })
      .catch(() => setFundamentalFailed(true))
    fetch("/api/screening/chip")
      .then(async (res) => {
        if (res.ok) setChip(await res.json())
      })
      .catch(() => {}) // 籌碼只是附加欄位，取不到時顯示「—」
  }, [])

  const unscored = data ? data.total - (data.counts.evaluated ?? 0) : 0

  return (
    <>
    <section className="space-y-3">
      <div>
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold text-white">全市場技術面掃描</h2>
          {data?.as_of && <UpdatedAt value={data.as_of} />}
        </div>
        {data?.as_of && (
          <p className="mt-1 text-xs text-muted-foreground">
            收盤後掃描 {data.total.toLocaleString()} 檔普通股中有 {data.passed.length} 檔四項條件全部符合
            {unscored > 0 && `；另有 ${unscored} 檔無法評分（掛牌未滿 60 天、沒有成交或資料未更新）`}
          </p>
        )}
      </div>
      <p className="text-xs leading-relaxed text-zinc-400">
        四項條件：收盤 &gt; SMA20 &gt; SMA60；MACD 大於 0 或剛金叉；RSI 在 40–70 或 KD 剛金叉；成交量超過前 5 日均量 1.5 倍。
        這只代表當天的技術條件，沒有看基本面與籌碼，也還沒有回測驗證，不是買進建議。成交值太小的股票可能不容易買賣。
      </p>
      {failed ? (
        <p role="alert" className="text-sm text-amber-400">暫時無法載入掃描結果（資料服務可能未啟動）</p>
      ) : !data ? (
        <Skeleton className="h-64 w-full bg-zinc-900" />
      ) : !data.as_of ? (
        <p className="text-sm text-muted-foreground">還沒有掃描結果，每天凌晨更新行情後會自動產生。</p>
      ) : data.passed.length === 0 ? (
        <p className="text-sm text-muted-foreground">這一天沒有股票同時符合四項條件。</p>
      ) : (
        <div className="max-h-160 overflow-auto rounded-md border border-zinc-800 bg-zinc-900">
          <Table>
            <TableHeader>
              <TableRow className="border-zinc-800 hover:bg-transparent">
                <TableHead className="text-zinc-400">股票</TableHead>
                <TableHead className="text-zinc-400">產業</TableHead>
                <TableHead className="text-right text-zinc-400">收盤</TableHead>
                <TableHead className="text-right text-zinc-400">成交值（億）</TableHead>
                <TableHead className="text-right text-zinc-400">量比</TableHead>
                <TableHead className="text-right text-zinc-400">RSI</TableHead>
                <TableHead className="text-zinc-400">偏多型態</TableHead>
                <TableHead className="text-zinc-400">基本面</TableHead>
                <TableHead className="text-zinc-400">籌碼</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.passed.map((stock) => (
                <TableRow key={stock.ticker} className="border-zinc-800">
                  <TableCell>
                    <Link href={`/stock/${stock.ticker}`} className="hover:underline">
                      <span className="mr-1.5 tabular-nums text-muted-foreground">{stock.ticker}</span>
                      <span className="text-zinc-200">{stock.name}</span>
                    </Link>
                  </TableCell>
                  <TableCell className="text-zinc-400">{stock.industry ?? "—"}</TableCell>
                  <TableCell className="text-right tabular-nums text-zinc-200">{stock.close.toLocaleString()}</TableCell>
                  <TableCell className="text-right tabular-nums text-zinc-200">{(stock.turnover / 1e8).toFixed(2)}</TableCell>
                  <TableCell className="text-right tabular-nums text-zinc-200">{stock.volume_ratio.toFixed(2)}</TableCell>
                  <TableCell className="text-right tabular-nums text-zinc-200">{stock.rsi?.toFixed(1) ?? "—"}</TableCell>
                  <TableCell className="text-zinc-400">{stock.patterns.join("、") || "—"}</TableCell>
                  <TableCell className={fundamental?.statuses[stock.ticker] === "passed" ? "text-red-400" : "text-zinc-500"}>
                    {fundamental?.statuses[stock.ticker] ? FUNDAMENTAL_LABEL[fundamental.statuses[stock.ticker]] : "—"}
                  </TableCell>
                  <ChipCell chip={chip} ticker={stock.ticker} />
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
    <hr id="fundamental" className="scroll-mt-4 border-zinc-800" />
    <FundamentalScanSection data={fundamental} failed={fundamentalFailed} chip={chip} />
    </>
  )
}
