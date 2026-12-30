"use client"

import type { ReactNode } from "react"
import { ArrowRight } from "lucide-react"
import { LoadError, Panel } from "@/components/panel"
import { SignalBadge } from "@/components/signal-badge"
import { StatCard } from "@/components/stat-card"
import { IntradayPanel } from "@/components/stock/intraday-panel"
import { OrderBook } from "@/components/stock/order-book"
import { Skeleton } from "@/components/ui/skeleton"
import { buildIndicatorSignals } from "@/lib/indicator-summary"
import { HELP } from "@/lib/help"
import type { StockChipData, StockData, StockProfile } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { changeColor } from "@/lib/utils"

const signed = (value: number) => `${value > 0 ? "+" : ""}${value.toLocaleString()}`

/** 一頁看重點，細節到各分頁看 */
export function OverviewTab({ ticker, refreshKey, data, intervalLabel, openTab }: {
  ticker: string; refreshKey: number; data: StockData | null; intervalLabel: string; openTab: (tab: string) => void
}) {
  const profile = useApi<StockProfile>(`/api/stock/${ticker}/profile`)
  const chip = useApi<StockChipData>(`/api/stock/${ticker}/chip`)
  const p = profile.data
  const institutional = chip.data?.institutional.reduce<StockChipData["institutional"][number] | null>((a, b) => a && a.date > b.date ? a : b, null)
  const margin = chip.data?.margin

  return (
    <div className="space-y-3">
      <div className="grid gap-3 lg:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)]">
        <IntradayPanel ticker={ticker} refreshKey={refreshKey} />
        <OrderBook ticker={ticker} refreshKey={refreshKey} />
      </div>

      <Panel title="技術訊號" help={HELP.signals} note={`依${intervalLabel} 計算`}>
        <div className="grid gap-x-8 px-4 pb-1 pt-1 sm:grid-cols-2 xl:grid-cols-3">
          {data ? buildIndicatorSignals(data).map((s, i) => <SignalBadge key={i} level={s.level} label={s.label} desc={s.desc} />) : <Skeleton className="my-2 h-16 bg-zinc-800" />}
        </div>
        {data?.patterns.length === 0 && <p className="px-4 pt-1 text-[0.8125rem] text-zinc-400">最近 5 根 K 棒沒有出現晨星、錘子線、吞噬等型態。</p>}
        <MoreButton onClick={() => openTab("stats")}>看全部指標</MoreButton>
      </Panel>

      <Section title="估值" more="看基本面" onMore={() => openTab("profile")} source={profile} what="估值資料">
        {p && <>
          <StatCard label="本益比 PE" value={p.pe_ratio?.toFixed(1) ?? "—"} updated={p.valuation_date ?? undefined} hint={p.pe_ratio == null ? "虧損或沒有資料" : "股價是每股盈餘的幾倍"} help={HELP.pe} />
          <StatCard label="殖利率" value={p.dividend_yield != null ? `${p.dividend_yield.toFixed(2)}%` : "—"} updated={p.valuation_date ?? undefined} hint="年度股利 ÷ 股價，不保證未來照發" help={HELP.dividendYield} />
          <StatCard label="每股盈餘（近四季）" value={p.eps?.toFixed(2) ?? "—"} sub={p.eps_period ? `至 ${p.eps_period}` : undefined} hint="每股賺多少元，負數是虧損" help={HELP.eps} />
          <StatCard label="市值" value={p.market_cap != null ? `${Math.round(p.market_cap).toLocaleString()} 億` : "—"} updated={p.price_date ?? undefined} hint={`${p.industry}・${p.listed_market}`} help={HELP.marketCap} />
        </>}
      </Section>

      <Section title="籌碼" more="看籌碼面" onMore={() => openTab("chip")} source={chip} what="籌碼資料">
        {chip.data && <>
          <StatCard label="外資買賣超" help={HELP.foreign} value={institutional ? `${signed(institutional.foreign)} 張` : "—"} valueClassName={changeColor(institutional?.foreign)} updated={institutional?.date} hint="最近一個交易日" />
          <StatCard label="投信買賣超" help={HELP.trust} value={institutional ? `${signed(institutional.trust)} 張` : "—"} valueClassName={changeColor(institutional?.trust)} updated={institutional?.date} hint="最近一個交易日" />
          <StatCard label="融資餘額" help={HELP.margin} value={margin ? `${margin.margin_balance.toLocaleString()} 張` : "—"} updated={margin?.date}
            change={margin ? { text: signed(margin.margin_balance_change), value: margin.margin_balance_change } : undefined} hint={margin ? "借錢買股、還沒還的張數" : "沒有資料，可能不能融資"} />
          <StatCard label="千張大戶" help={HELP.bigHolder} value={chip.data.big_holder ? `${chip.data.big_holder.ratio.toFixed(2)}%` : "—"} updated={chip.data.big_holder?.date} hint="持股占比，每週更新" />
        </>}
      </Section>
    </div>
  )
}

function MoreButton({ onClick, children, className = "" }: { onClick: () => void; children: ReactNode; className?: string }) {
  return (
    <button type="button" onClick={onClick} className={`flex min-h-11 items-center gap-1 rounded-lg px-4 text-[0.8125rem] text-sky-400 hover:text-sky-300 ${className}`}>
      {children}<ArrowRight size={14} aria-hidden="true" />
    </button>
  )
}

function Section({ title, more, onMore, source, what, children }: {
  title: string; more: string; onMore: () => void; source: { data: unknown; failed: boolean; retry: () => void }; what: string; children: ReactNode
}) {
  return (
    <section aria-label={title}>
      <div className="flex items-center justify-between">
        <h2 className="px-1 text-[0.9375rem] font-semibold text-zinc-100">{title}</h2>
        <MoreButton onClick={onMore} className="-mr-3">{more}</MoreButton>
      </div>
      {source.failed && !source.data ? <div className="surface"><LoadError what={what} retry={source.retry} /></div> : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {source.data ? children : [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)}
        </div>
      )}
    </section>
  )
}
