"use client"

import { useEffect, useState } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { UpdatedAt } from "@/components/updated-at"
import type { MarketContext, MarketEnvironment, MarketRisk } from "@/lib/types"
import { formatDate } from "@/lib/utils"

// 台股慣例：紅漲綠跌，多頭用紅、空頭用綠
const STATE_TEXT: Record<MarketEnvironment, string> = { 多頭: "text-red-400", 盤整: "text-amber-400", 空頭: "text-emerald-400" }

const signed = (value: number, digits: number) => `${value > 0 ? "+" : ""}${value.toFixed(digits)}`
const RISKS: Record<MarketRisk["id"], { label: string; rule: string; format: (value: number) => string }> = {
  foreign: { label: "外資近 20 日買賣超", rule: "賣超算風險", format: (v) => `${signed(v / 1e8, 0)} 億` },
  usdtwd: { label: "美元兌台幣 20 日變化", rule: "台幣貶值超過 1.5% 算風險", format: (v) => `${signed(v, 2)}%` },
  us10y: { label: "美債 10 年殖利率 20 日變化", rule: "上升超過 0.3 個百分點算風險", format: (v) => `${signed(v, 2)} 個百分點` },
  breadth: { label: "站上季線的股票比例", rule: "不到 30% 算風險", format: (v) => `${(v * 100).toFixed(0)}%` },
}

export function MarketContextCard() {
  const [data, setData] = useState<MarketContext | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    fetch("/api/market/context")
      .then(async (res) => {
        if (!res.ok) throw new Error()
        setData(await res.json())
      })
      .catch(() => setFailed(true))
  }, [])

  if (!failed && !data) return <Skeleton className="h-32 w-full bg-zinc-900" />
  return (
    <section id="context" className="scroll-mt-4 rounded-md border border-zinc-800 bg-zinc-900 p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm text-zinc-400">市場環境</h2>
        {data?.as_of && <UpdatedAt value={data.as_of} />}
      </div>
      {failed ? (
        <p role="alert" className="mt-2 text-sm text-amber-400">暫時無法載入市場環境（資料服務可能未啟動）</p>
      ) : !data?.as_of ? (
        <p className="mt-2 text-sm text-muted-foreground">還沒有計算結果，每天凌晨更新行情後會自動產生。</p>
      ) : (
        <>
          <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className={`text-2xl font-semibold ${data.state ? STATE_TEXT[data.state] : "text-zinc-400"}`}>{data.state ?? "無法判定"}</span>
            <span className="text-xs text-zinc-400">
              {data.state ? `從 ${formatDate(data.since!)} 開始` : "部分資料還沒取得"}
              {data.pending && `；最近一天的條件是「${data.pending}」，連續 3 天才會切換`}
            </span>
          </div>
          <p className="mt-2 text-xs text-zinc-300">
            加權指數 {data.taiex!.toLocaleString()}，在季線 {data.ma60!.toLocaleString(undefined, { maximumFractionDigits: 0 })} 之{data.taiex! > data.ma60! ? "上" : "下"}（{signed((data.taiex! / data.ma60! - 1) * 100, 1)}%）
          </p>
          <ul className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-2">
            {data.risks.map((risk) => (
              <li key={risk.id} className="text-xs">
                <span className={risk.active ? "text-amber-400" : "text-zinc-300"}>
                  {risk.active ? "⚠ " : ""}{RISKS[risk.id].label}：<span className="tabular-nums">{risk.value == null ? "—" : RISKS[risk.id].format(risk.value)}</span>
                </span>
                <span className="ml-1.5 text-zinc-500">{RISKS[risk.id].rule}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs leading-relaxed text-muted-foreground">
            指數在季線上、風險不超過 1 項是多頭；在季線下、風險 2 項以上是空頭；其餘是盤整。這是風險提醒，不是漲跌預測，也不會自動改變選股名單。
          </p>
        </>
      )}
    </section>
  )
}
