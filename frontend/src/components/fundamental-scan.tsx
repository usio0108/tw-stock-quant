import Link from "next/link"
import { ChipCell } from "@/components/chip-signals"
import { Skeleton } from "@/components/ui/skeleton"
import { UpdatedAt } from "@/components/updated-at"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { ChipSignals, FundamentalScan } from "@/lib/types"
import { changeColor } from "@/lib/utils"

export function FundamentalScanSection({ data, failed, chip }: { data: FundamentalScan | null; failed: boolean; chip: ChipSignals | null }) {
  const { passed = 0, failed: rejected = 0, unknown = 0 } = data?.counts ?? {}
  const both = data?.passed.filter((stock) => stock.technical).length ?? 0

  return (
    <section className="space-y-3">
      <div>
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold text-white">全市場基本面合格名單</h2>
          {data?.scanned_at && <UpdatedAt value={data.scanned_at} />}
        </div>
        {data?.scanned_at && (
          <p className="mt-1 text-xs text-muted-foreground">
            {(passed + rejected + unknown).toLocaleString()} 檔普通股中有 {passed} 檔四項全部符合，其中 {both} 檔技術面也符合；另有 {unknown} 檔無法判定
          </p>
        )}
      </div>
      <p className="text-xs leading-relaxed text-zinc-400">
        四項條件：最近四季都賺錢；近四季 ROE 超過 12%；最近三個月營收都比去年同月成長；年度 F-score 至少 6 分（滿分 9）。
        金融業不適用 F-score，所以不會出現在名單裡，不代表體質不好。這是研究用的初步篩選，還沒有回測驗證，不是買進建議。
      </p>
      {failed ? (
        <p role="alert" className="text-sm text-amber-400">暫時無法載入基本面名單（資料服務可能未啟動）</p>
      ) : !data ? (
        <Skeleton className="h-64 w-full bg-zinc-900" />
      ) : !data.scanned_at ? (
        <p className="text-sm text-muted-foreground">還沒有掃描結果，每天凌晨更新財報後會自動產生。</p>
      ) : (
        <div className="max-h-160 overflow-auto rounded-md border border-zinc-800 bg-zinc-900">
          <Table>
            <TableHeader>
              <TableRow className="border-zinc-800 hover:bg-transparent">
                <TableHead className="text-zinc-400">股票</TableHead>
                <TableHead className="text-zinc-400">產業</TableHead>
                <TableHead className="text-right text-zinc-400">ROE</TableHead>
                <TableHead className="text-right text-zinc-400">營收年增（最近三個月）</TableHead>
                <TableHead className="text-right text-zinc-400">F-score</TableHead>
                <TableHead className="text-zinc-400">財報</TableHead>
                <TableHead className="text-zinc-400">技術面</TableHead>
                <TableHead className="text-zinc-400">籌碼</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.passed.map((stock) => (
                <TableRow key={stock.ticker} className="border-zinc-800">
                  <TableCell>
                    <Link href={`/stock/${stock.ticker}?tab=profile`} className="hover:underline">
                      <span className="mr-1.5 tabular-nums text-muted-foreground">{stock.ticker}</span>
                      <span className="text-zinc-200">{stock.name}</span>
                    </Link>
                  </TableCell>
                  <TableCell className="text-zinc-400">{stock.industry ?? "—"}</TableCell>
                  <TableCell className="text-right tabular-nums text-zinc-200">{stock.roe.toFixed(1)}%</TableCell>
                  <TableCell className="space-x-2 text-right tabular-nums">
                    {stock.revenue_yoy.map((yoy, i) => <span key={i} className={changeColor(yoy)}>{yoy.toFixed(0)}%</span>)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums text-zinc-200">
                    {stock.f_score[0] === stock.f_score[1] ? stock.f_score[0] : `${stock.f_score[0]}–${stock.f_score[1]}`}
                  </TableCell>
                  <TableCell className="tabular-nums text-zinc-400">{stock.period.slice(0, 4)}Q{Number(stock.period.slice(5, 7)) / 3}</TableCell>
                  <TableCell className={stock.technical ? "text-red-400" : "text-zinc-500"}>{stock.technical ? "符合" : "—"}</TableCell>
                  <ChipCell chip={chip} ticker={stock.ticker} />
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
  )
}
