"use client"

import { useEffect, useMemo, useState, type ReactNode } from "react"
import Link from "next/link"
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, Search } from "lucide-react"
import { MarketContextCard } from "@/components/market-context"
import { LoadError, Panel } from "@/components/panel"
import { ScreeningSample } from "@/components/screening-sample"
import { Select } from "@/components/select"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { buildCandidates, inView, selectCandidates, type Candidate, type CandidateFilter, type CandidateView, type SortKey } from "@/lib/candidates"
import { SETTINGS } from "@/lib/settings"
import type { ChipSignals, FundamentalScan, FundamentalScanStatus, TechnicalScan } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { changeColor, cn } from "@/lib/utils"

const VIEWS: { id: CandidateView; title: string; hint: string; sort: SortKey }[] = [
  { id: "both", title: "兩項都符合", hint: "技術面與基本面都過關", sort: "turnover" },
  { id: "technical", title: "技術面符合", hint: "均線、MACD、動能、量能都偏多", sort: "turnover" },
  { id: "fundamental", title: "基本面合格", hint: "賺錢、營收成長、財務穩健", sort: "roe" },
]
const STATUS: Record<FundamentalScanStatus, string> = { passed: "合格", failed: "不合格", unknown: "無法判定" }

const fScore = ([low, high]: [number, number]) => low === high ? `${low}` : `${low}–${high}`

interface Column { key: SortKey; label: string; side: "technical" | "fundamental"; cell: (stock: Candidate) => ReactNode }
const COLUMNS: Column[] = [
  { key: "close", label: "收盤", side: "technical", cell: (s) => s.tech?.close.toLocaleString() },
  { key: "turnover", label: "成交值（億）", side: "technical", cell: (s) => s.tech && (s.tech.turnover / 1e8).toFixed(2) },
  { key: "volume_ratio", label: "量比", side: "technical", cell: (s) => s.tech?.volume_ratio.toFixed(2) },
  { key: "rsi", label: "RSI", side: "technical", cell: (s) => s.tech?.rsi?.toFixed(1) },
  { key: "roe", label: "ROE", side: "fundamental", cell: (s) => s.fund && `${s.fund.roe.toFixed(1)}%` },
  { key: "revenue", label: "營收年增（近三月）", side: "fundamental", cell: (s) => s.fund && (
    <span className="inline-flex gap-2">{s.fund.revenue_yoy.map((yoy, i) => <span key={i} className={changeColor(yoy)}>{yoy.toFixed(0)}%</span>)}</span>
  ) },
  { key: "f_score", label: "F-score", side: "fundamental", cell: (s) => s.fund && fScore(s.fund.f_score) },
]

export function ScreeningView({ minTurnover }: { minTurnover: number }) {
  const technical = useApi<TechnicalScan>("/api/screening/technical")
  const fundamental = useApi<FundamentalScan>("/api/screening/fundamental")
  const chip = useApi<ChipSignals>("/api/screening/chip")
  const [filter, setFilter] = useState<CandidateFilter>({ view: "both", query: "", industry: "", chipOnly: false, minTurnover, sort: "turnover", desc: true })
  const { view } = filter
  const update = (change: Partial<CandidateFilter>) => setFilter((old) => ({ ...old, ...change }))
  const show = (view: CandidateView) => update({ view, industry: "", sort: VIEWS.find((v) => v.id === view)!.sort, desc: true })

  useEffect(() => {
    if (window.location.hash === "#fundamental") show("fundamental") // 參考書的連結
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const stocks = useMemo(() => buildCandidates(technical.data, fundamental.data, chip.data), [technical.data, fundamental.data, chip.data])
  const inCurrent = stocks.filter((stock) => inView(stock, filter.view))
  const rows = selectCandidates(stocks, filter)
  const industries = [...new Set(inCurrent.flatMap((stock) => stock.industry ?? []))].sort((a, b) => a.localeCompare(b, "zh-TW"))
  const columns = COLUMNS.filter((column) => filter.view === "both" || column.side === filter.view)

  // 目前這一頁需要的來源；兩項都符合要兩份都到齊才算得出來
  const needed = [...(view === "both" ? [technical, fundamental] : [view === "technical" ? technical : fundamental]), ...(filter.chipOnly ? [chip] : [])]
  const broken = needed.find((source) => source.failed && !source.data)
  const waiting = needed.some((source) => !source.data)
  const counted = (id: CandidateView) => (id === "fundamental" || technical.data?.as_of) && (id === "technical" || fundamental.data?.scanned_at)
  const updated = view === "fundamental" ? fundamental.data?.scanned_at : technical.data?.as_of
  const neverScanned = !waiting && (!counted(view) || (filter.chipOnly && !chip.data?.as_of))

  return (
    <div className="mx-auto max-w-[80rem] space-y-3 px-4 py-4 md:px-6">
      <h1 className="flex h-9 items-center text-xl font-semibold text-white">每週選股</h1>

      <div role="group" aria-label="選擇名單" className="grid grid-cols-3 gap-3">
        {VIEWS.map(({ id, title, hint }) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => show(id)}
            className={cn("surface min-w-0 cursor-pointer px-4 py-3.5 text-left outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring max-md:px-3",
              view === id ? "surface-selected" : "hover:brightness-115")}>
            <span className="block text-[0.8125rem] text-zinc-400">{title}</span>
            <span className="mt-1 block text-[1.75rem] font-semibold leading-9 tracking-[-0.025em] tabular-nums text-white">
              {counted(id) ? stocks.filter((stock) => inView(stock, id)).length : "—"}<span className="ml-1 text-sm font-normal tracking-normal text-zinc-400">檔</span>
            </span>
            <span className="mt-1 block text-[0.8125rem] leading-normal text-zinc-400 max-md:hidden">{hint}</span>
          </button>
        ))}
      </div>

      <MarketContextCard />

      <Panel id="fundamental" title={VIEWS.find((v) => v.id === view)!.title} note={!waiting && !neverScanned && `顯示 ${rows.length}／${inCurrent.length} 檔`} updated={updated}>
        <div className="flex flex-wrap items-center gap-2 px-4 py-2">
          <div className="relative w-full md:w-52">
            <Search size={14} aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
            <Input type="search" aria-label="搜尋名單" placeholder="代碼或名稱" value={filter.query} onChange={(event) => update({ query: event.target.value })} className="h-9 border-zinc-700 pl-8 max-md:h-11" />
          </div>
          <Select aria-label="產業" value={filter.industry} onChange={(event) => update({ industry: event.target.value })} className="w-40 max-md:flex-1">
            <option value="">全部產業</option>
            {industries.map((name) => <option key={name}>{name}</option>)}
          </Select>
          {view !== "fundamental" && (
            <Select aria-label="最低成交值" value={filter.minTurnover} onChange={(event) => update({ minTurnover: Number(event.target.value) })} className="w-44 max-md:flex-1">
              {SETTINGS.turnover.options.map(([value, label]) => <option key={value} value={value}>{value === "0" ? "成交值不限" : `成交值 ${label}`}</option>)}
            </Select>
          )}
          <Select aria-label="排序" value={filter.sort} onChange={(event) => update({ sort: event.target.value as SortKey, desc: true })} className="w-full md:hidden">
            {columns.map((column) => <option key={column.key} value={column.key}>依{column.label}由大到小</option>)}
          </Select>
          <label className="flex h-9 cursor-pointer items-center gap-2 px-1 text-sm text-zinc-300 max-md:h-11">
            <input type="checkbox" checked={filter.chipOnly} onChange={(event) => update({ chipOnly: event.target.checked })} className="size-4 accent-primary" />
            只看法人在買
          </label>
          {chip.failed && !chip.data && <span role="status" className="text-[0.8125rem] text-amber-300">籌碼資料暫時取不到</span>}
        </div>

        {broken ? <LoadError what={broken === technical ? "技術面掃描" : broken === chip ? "籌碼資料" : "基本面名單"} retry={broken.retry} />
          : waiting ? <Skeleton className="m-4 h-64 bg-zinc-800" />
          : neverScanned ? <p className="px-4 py-8 text-sm text-zinc-400">資料還沒準備好，每天凌晨更新後會自動產生。</p>
          : rows.length === 0 ? <p className="px-4 py-8 text-sm text-zinc-300">{inCurrent.length ? "沒有符合篩選條件的股票，放寬上面的條件試試。" : "最近一次掃描沒有股票符合。"}</p>
          : <>
              <CandidateTable rows={rows} columns={columns} filter={filter} onSort={(sort) => update({ sort, desc: sort === filter.sort ? !filter.desc : sort !== "ticker" })} />
              <CandidateList rows={rows} columns={columns} view={view} />
            </>}
        <Rules technical={technical.data} fundamental={fundamental.data} />
      </Panel>

      <ScreeningSample />
    </div>
  )
}

function StockLink({ stock, view, children }: { stock: Candidate; view: CandidateView; children: ReactNode }) {
  return <Link href={`/stock/${stock.ticker}${view === "fundamental" ? "?tab=profile" : ""}`} className="block hover:underline">{children}</Link>
}

/** 另一面的結果；兩項都符合的名單不用重複說 */
function OtherSide({ stock, view }: { stock: Candidate; view: CandidateView }) {
  if (view === "both") return null
  const passed = stock.technical === true && stock.fund != null
  const text = view === "technical" ? `基本面${stock.fundamental ? STATUS[stock.fundamental] : "無資料"}` : stock.technical == null ? "技術面無資料" : stock.technical ? "技術面符合" : "技術面未符合"
  return <span className={cn("whitespace-nowrap rounded-md px-1.5 py-0.5 text-[0.8125rem]", passed ? "bg-sky-400/12 text-sky-300" : "text-zinc-400")}>{text}</span>
}

// 紅＝法人在買；琥珀＝融資過熱的提醒，不是漲跌
function Chips({ stock }: { stock: Candidate }) {
  return stock.chip.map((signal) => (
    <span key={signal.id} className={cn("whitespace-nowrap rounded-md px-1.5 py-0.5 text-[0.8125rem]", signal.positive ? "bg-red-400/12 text-red-400" : "bg-amber-400/12 text-amber-300")}>
      {signal.positive ? "" : "⚠ "}{signal.label}
    </span>
  ))
}

function CandidateTable({ rows, columns, filter, onSort }: { rows: Candidate[]; columns: Column[]; filter: CandidateFilter; onSort: (key: SortKey) => void }) {
  const { view, sort, desc } = filter
  const header = (key: SortKey, label: string, right: boolean) => {
    const Icon = sort !== key ? ArrowUpDown : desc ? ArrowDown : ArrowUp
    return (
      <th key={key} scope="col" aria-sort={sort !== key ? "none" : desc ? "descending" : "ascending"}
        className={cn("sticky top-0 z-10 bg-[oklch(0.21_0.007_262)] px-3 font-normal", right ? "text-right" : "left-0 z-20 pl-4 text-left")}>
        <button type="button" onClick={() => onSort(key)} className={cn("inline-flex h-10 items-center gap-1 whitespace-nowrap hover:text-white", sort === key ? "text-white" : "text-zinc-400")}>
          {label}<Icon size={12} aria-hidden="true" className={sort === key ? "" : "opacity-50"} />
        </button>
      </th>
    )
  }
  return (
    <div className="max-h-[42rem] overflow-auto bg-[oklch(0.21_0.007_262)] max-md:hidden">
      <table className="w-full border-separate border-spacing-0 text-sm [&_td]:border-t [&_td]:border-white/6">
        <thead>
          <tr>
            {header("ticker", "股票", false)}
            {columns.map((column) => header(column.key, column.label, true))}
            <th scope="col" className="sticky top-0 z-10 bg-[oklch(0.21_0.007_262)] px-4 text-left font-normal text-zinc-400">訊號</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((stock) => (
            <tr key={stock.ticker} className="group">
              <td className="sticky left-0 bg-[oklch(0.21_0.007_262)] py-2 pl-4 pr-3 group-hover:bg-zinc-800">
                <StockLink stock={stock} view={view}>
                  <span className="whitespace-nowrap font-medium text-zinc-100">{stock.name}</span>
                  <span className="block whitespace-nowrap text-[0.8125rem] tabular-nums text-zinc-400">{stock.ticker}・{stock.industry ?? "未分類"}</span>
                </StockLink>
              </td>
              {columns.map((column) => <td key={column.key} className="whitespace-nowrap px-3 text-right tabular-nums text-zinc-200 group-hover:bg-zinc-800">{column.cell(stock) ?? "—"}</td>)}
              <td className="px-4 py-2 group-hover:bg-zinc-800"><span className="flex flex-wrap items-center gap-1"><OtherSide stock={stock} view={view} /><Chips stock={stock} /></span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CandidateList({ rows, columns, view }: { rows: Candidate[]; columns: Column[]; view: CandidateView }) {
  return (
    <ul className="divide-y divide-white/6 border-t border-white/6 md:hidden">
      {rows.map((stock) => (
        <li key={stock.ticker} className="px-4 py-3">
          <StockLink stock={stock} view={view}>
            <span className="text-base font-medium text-zinc-100">{stock.name}</span>
            <span className="ml-2 text-[0.8125rem] tabular-nums text-zinc-400">{stock.ticker}・{stock.industry ?? "未分類"}</span>
          </StockLink>
          <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
            {columns.map((column) => (
              <div key={column.key} className={cn("flex items-baseline justify-between gap-2", column.key === "revenue" && "order-last col-span-2")}>
                <dt className="text-[0.8125rem] text-zinc-400">{column.label}</dt><dd className="tabular-nums text-zinc-100">{column.cell(stock) ?? "—"}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-2 flex flex-wrap gap-1 empty:hidden"><OtherSide stock={stock} view={view} /><Chips stock={stock} /></div>
        </li>
      ))}
    </ul>
  )
}

function Rules({ technical, fundamental }: { technical: TechnicalScan | null; fundamental: FundamentalScan | null }) {
  const unscored = technical ? technical.total - (technical.counts.evaluated ?? 0) : 0
  const { passed = 0, failed = 0, unknown = 0 } = fundamental?.counts ?? {}
  return (
    <details className="group border-t border-white/6">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-1 px-4 text-[0.8125rem] text-zinc-400 hover:text-zinc-200 [&::-webkit-details-marker]:hidden">
        怎麼選出來的？這不是買進建議<ChevronDown size={14} aria-hidden="true" className="transition-transform group-open:rotate-180" />
      </summary>
      <div className="max-w-[75ch] space-y-2 px-4 pb-4 text-[0.8125rem] leading-relaxed text-zinc-400">
        <p><strong className="font-medium text-zinc-200">技術面四項：</strong>收盤 &gt; SMA20 &gt; SMA60；MACD 大於 0 或剛金叉；RSI 在 40–70 或 KD 剛金叉；成交量超過前 5 日均量 1.5 倍。
          {technical?.as_of && `共掃描 ${technical.total.toLocaleString()} 檔${unscored > 0 ? `，${unscored} 檔無法評分（掛牌未滿 60 天、沒有成交或資料未更新）` : ""}。`}</p>
        <p><strong className="font-medium text-zinc-200">基本面四項：</strong>最近四季都賺錢；近四季 ROE 超過 12%；最近三個月營收都比去年同月成長；年度 F-score 至少 6 分（滿分 9）。
          {fundamental?.scanned_at && `共掃描 ${(passed + failed + unknown).toLocaleString()} 檔，${unknown} 檔無法判定。`}金融業不適用 F-score，不會出現在名單裡，不代表體質不好。</p>
        <p>兩邊都是研究用的初步篩選，還沒有回測驗證。成交值太小的股票可能不容易買賣。基本面名單沒有當日行情，所以不能用成交值篩選。</p>
      </div>
    </details>
  )
}
