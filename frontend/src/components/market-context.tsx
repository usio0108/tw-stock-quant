"use client"

import { ChevronDown, TriangleAlert } from "lucide-react"
import { LoadError, StaleNote } from "@/components/panel"
import { UpdatedAt } from "@/components/updated-at"
import { Skeleton } from "@/components/ui/skeleton"
import type { MarketContext, MarketEnvironment, MarketRisk } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { formatDate } from "@/lib/utils"

// 台股慣例：紅漲綠跌，多頭用紅、空頭用綠
const STATE_TEXT: Record<MarketEnvironment, string> = { 多頭: "text-red-400", 盤整: "text-amber-400", 空頭: "text-emerald-400" }

const signed = (value: number, digits: number) => `${value > 0 ? "+" : ""}${value.toFixed(digits)}`
const RISKS: Record<MarketRisk["id"], { short: string; label: string; rule: string; format: (value: number) => string }> = {
  foreign: { short: "外資賣超", label: "外資近 20 日買賣超", rule: "賣超算風險", format: (v) => `${signed(v / 1e8, 0)} 億` },
  usdtwd: { short: "台幣急貶", label: "美元兌台幣 20 日變化", rule: "台幣貶值超過 1.5% 算風險", format: (v) => `${signed(v, 2)}%` },
  us10y: { short: "美債利率急升", label: "美債 10 年殖利率 20 日變化", rule: "上升超過 0.3 個百分點算風險", format: (v) => `${signed(v, 2)} 個百分點` },
  breadth: { short: "多數股票跌破季線", label: "站上季線的股票比例", rule: "不到 30% 算風險", format: (v) => `${(v * 100).toFixed(0)}%` },
}

export function MarketContextCard({ refreshKey = 0 }: { refreshKey?: number }) {
  const { data, failed, retry } = useApi<MarketContext>("/api/market/context", refreshKey)

  if (!data) {
    return failed
      ? <section id="context" className="surface"><LoadError what="市場環境" retry={retry} /></section>
      : <Skeleton className="h-14 w-full rounded-2xl bg-zinc-900" />
  }
  if (!data.as_of) {
    return (
      <section id="context" className="surface px-4 py-3 text-sm text-zinc-300">
        市場環境還沒有計算結果，每天凌晨更新行情後會自動產生。
      </section>
    )
  }
  const active = data.risks.filter((risk) => risk.active)
  const gap = (data.taiex! / data.ma60! - 1) * 100
  return (
    <section id="context" className="relative scroll-mt-4 surface">
      <div className="absolute right-4 top-4 z-10"><UpdatedAt value={data.as_of} /></div>
      {failed && <StaleNote className="px-4 pt-3" />}
      <details className="group">
        <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-5 gap-y-1.5 rounded-2xl py-3.5 pl-4 pr-12 hover:bg-white/3 [&::-webkit-details-marker]:hidden">
          <span className="flex items-baseline gap-2">
            <span className="text-[0.8125rem] text-zinc-400">中期環境</span>
            <span className={`text-xl font-semibold ${data.state ? STATE_TEXT[data.state] : "text-zinc-300"}`}>{data.state ?? "無法判定"}</span>
          </span>
          <span className="text-sm tabular-nums text-zinc-200">收盤在季線{gap > 0 ? "上" : "下"} {Math.abs(gap).toFixed(1)}%</span>
          <span className={`flex items-center gap-1.5 text-sm ${active.length ? "text-amber-300" : "text-zinc-200"}`}>
            {active.length > 0 && <TriangleAlert size={14} aria-hidden="true" />}
            風險 {active.length}/{data.risks.length}{active.length > 0 && `：${active.map((risk) => RISKS[risk.id].short).join("、")}`}
          </span>
          <span className="ml-auto flex items-center gap-1 text-[0.8125rem] text-zinc-400">
            怎麼判斷<ChevronDown size={14} aria-hidden="true" className="transition-transform group-open:rotate-180" />
          </span>
        </summary>
        <div className="border-t border-white/6 px-4 py-3">
          <dl className="grid gap-x-8 sm:grid-cols-2">
            {data.risks.map((risk) => (
              <div key={risk.id} className="flex items-baseline justify-between gap-3 border-b border-white/6 py-1.5 text-sm">
                <dt className="text-zinc-300">{RISKS[risk.id].label}<span className="ml-2 text-[0.8125rem] text-zinc-400">{RISKS[risk.id].rule}</span></dt>
                <dd className={`shrink-0 tabular-nums ${risk.active ? "text-amber-300" : "text-zinc-100"}`}>{risk.value == null ? "—" : RISKS[risk.id].format(risk.value)}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-3 grid gap-x-8 gap-y-3 text-[0.8125rem] leading-relaxed text-zinc-400 sm:grid-cols-2">
            <div>
              <h3 className="font-medium text-zinc-200">多頭、空頭怎麼分</h3>
              <p>
                加權指數收盤 {data.taiex!.toLocaleString()}，季線（60 日均線）{Math.round(data.ma60!).toLocaleString()}。
                在季線上、風險不超過 1 項是多頭；在季線下、風險 2 項以上是空頭；其餘是盤整。
                {data.since && `目前狀態從 ${formatDate(data.since)} 開始。`}
                {data.pending && `最近一天的條件是「${data.pending}」，連續 3 天才會切換。`}
              </p>
            </div>
            <div>
              <h3 className="font-medium text-zinc-200">看的時候要注意</h3>
              <p>
                看的是最近一季的趨勢，不是今天的漲跌。這是風險提醒，不是漲跌預測：約 9 年試算中，多頭以外的時期跌起來約深一倍，但之後的平均漲跌差不多。站上季線的比例只有不到一年資料，還沒長期驗證。它不會自動改變選股名單。
              </p>
            </div>
          </div>
        </div>
      </details>
    </section>
  )
}
