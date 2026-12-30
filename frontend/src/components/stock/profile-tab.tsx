"use client"

import { useEffect, useState } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { StatCard } from "@/components/stat-card"
import { DividendPanel } from "@/components/stock/dividend-panel"
import { FundamentalPanel } from "@/components/stock/fundamental-panel"
import type { StockProfile } from "@/lib/types"
import { HELP } from "@/lib/help"

export function ProfileTab({ ticker }: { ticker: string }) {
  return <div className="space-y-6"><ProfileSummary key={`summary-${ticker}`} ticker={ticker} /><FundamentalPanel key={ticker} ticker={ticker} /><DividendPanel key={`dividend-${ticker}`} ticker={ticker} /></div>
}

function ProfileSummary({ ticker }: { ticker: string }) {
  const [data, setData] = useState<StockProfile | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    setLoading(true)
    setData(null)
    setError(null)
    fetch(`/api/stock/${ticker}/profile`, { signal: ctrl.signal })
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok) throw new Error(json.error ?? "Unknown error")
        setData(json)
      })
      .catch((e: unknown) => {
        if (e instanceof Error && e.name === "AbortError") return
        setError(e instanceof Error ? e.message : "Failed to load data")
      })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false) })
    return () => ctrl.abort()
  }, [ticker])

  if (error) {
    return (
      <div className="flex items-center justify-center h-24 text-sm text-muted-foreground">
        暫時無法載入基本面資料（資料服務可能未啟動）
      </div>
    )
  }

  if (loading || !data) {
    return (
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[...Array(9)].map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)}
      </div>
    )
  }

  const reportBasis = data.valuation_period ? `${data.valuation_period} 財報` : undefined

  return (
    <div className="space-y-4">
      {data.partial && (
        <p role="status" className="text-xs text-amber-400">部分資料來源暫時無回應，顯示「—」的欄位可能不是真的沒有資料。</p>
      )}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard
          label="本益比 PE"
          help={HELP.pe}
          value={data.pe_ratio != null ? data.pe_ratio.toFixed(1) : "—"}
          sub={reportBasis}
          updated={data.valuation_date ?? undefined}
          hint="股價 ÷ 最近四季每股盈餘，數字越低代表用越便宜的價格買到獲利；虧損公司沒有本益比"
        />
        <StatCard
          label="股價淨值比 PB"
          help={HELP.pb}
          value={data.pb_ratio != null ? data.pb_ratio.toFixed(2) : "—"}
          sub={reportBasis}
          updated={data.valuation_date ?? undefined}
          hint="股價 ÷ 每股淨值，PB < 1 代表股價低於公司帳面價值"
        />
        <StatCard
          label="殖利率"
          help={HELP.dividendYield}
          value={data.dividend_yield != null ? `${data.dividend_yield.toFixed(2)}%` : "—"}
          sub={data.dividend_year != null ? `${data.dividend_year} 年度股利` : undefined}
          updated={data.valuation_date ?? undefined}
          hint="已公告的年度股利（含盈餘配股）÷ 股價，股利是過去的，不保證未來照發"
        />
        <StatCard
          label="每股盈餘（近四季）"
          help={HELP.eps}
          value={data.eps != null ? data.eps.toFixed(2) : "—"}
          sub={data.eps_period ? `至 ${data.eps_period}` : undefined}
          hint="最近四季歸屬母公司的獲利，除以目前發行股數；負數代表虧損"
        />
        <StatCard
          label="52 週高低"
          help={HELP.week52}
          value={data.week52_high != null ? data.week52_high.toLocaleString() : "—"}
          sub={data.week52_low != null ? `低 ${data.week52_low.toLocaleString()}` : undefined}
          hint="近一年股價的最高、最低點，可以看出目前位階是偏高還偏低"
        />
        <StatCard
          label="市值"
          help={HELP.marketCap}
          value={data.market_cap != null ? `${data.market_cap.toLocaleString()} 億` : "—"}
          updated={data.price_date ?? undefined}
          hint="公司現在市場上值多少錢，數字越大通常代表越穩定、波動較小"
        />
        <StatCard
          label="發行股數"
          help={HELP.shares}
          value={data.shares_outstanding != null ? `${data.shares_outstanding.toFixed(2)} 億股` : "—"}
          sub={data.paid_in_capital != null ? `實收資本額 ${data.paid_in_capital.toLocaleString()} 億元` : undefined}
          hint="公司已發行的普通股總數，股數越多、股價要上漲所需資金越多"
        />
        <StatCard
          label="產業別 / 上市櫃"
          help={HELP.industry}
          value={data.industry}
          sub={data.listed_market}
          hint="同產業的股票表現常常連動，可以拿來跟同業比較"
        />
        <StatCard
          label="分析師目標價"
          help={HELP.analystTarget}
          value={data.analyst_target != null ? data.analyst_target.toLocaleString() : "—"}
          sub={data.analyst_count != null ? `${data.analyst_count} 位分析師` : undefined}
          hint="分析師對股價的平均預期，僅供參考、不是保證"
        />
      </div>

    </div>
  )
}
