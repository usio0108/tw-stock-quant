import type { ChipSignal, ChipSignals, FundamentalScan, FundamentalScanStatus, TechnicalScan } from "@/lib/types"

/** 同一檔股票在三份掃描裡的結果。沒有通過的那一面只知道狀態，沒有數字 */
export interface Candidate {
  ticker: string
  name: string
  industry: string | null
  technical: boolean | null // null＝技術面掃描沒載入或還沒跑過
  fundamental: FundamentalScanStatus | null // null＝基本面名單沒載入或沒掃到
  tech: TechnicalScan["passed"][number] | null
  fund: FundamentalScan["passed"][number] | null
  chip: ChipSignal[]
}

export type CandidateView = "both" | "technical" | "fundamental"
export type SortKey = "ticker" | "close" | "turnover" | "volume_ratio" | "rsi" | "roe" | "revenue" | "f_score"

export function buildCandidates(technical: TechnicalScan | null, fundamental: FundamentalScan | null, chip: ChipSignals | null): Candidate[] {
  const techs = new Map(technical?.passed.map((stock) => [stock.ticker, stock]))
  const funds = new Map(fundamental?.passed.map((stock) => [stock.ticker, stock]))
  return [...new Set([...techs.keys(), ...funds.keys()])].map((ticker) => {
    const tech = techs.get(ticker) ?? null
    const fund = funds.get(ticker) ?? null
    const { name, industry } = (tech ?? fund)!
    return { ticker, name, industry, tech, fund, technical: tech ? true : technical?.as_of ? false : null,
      fundamental: fund ? "passed" : fundamental?.statuses[ticker] ?? null, chip: chip?.stocks[ticker] ?? [] }
  })
}

export function inView(stock: Candidate, view: CandidateView) {
  return (view === "fundamental" || stock.tech != null) && (view === "technical" || stock.fund != null)
}

const SORT_VALUE: Record<SortKey, (stock: Candidate) => number | string | null | undefined> = {
  ticker: (s) => s.ticker,
  close: (s) => s.tech?.close,
  turnover: (s) => s.tech?.turnover,
  volume_ratio: (s) => s.tech?.volume_ratio,
  rsi: (s) => s.tech?.rsi,
  roe: (s) => s.fund?.roe,
  revenue: (s) => s.fund?.revenue_yoy.at(-1),
  f_score: (s) => s.fund?.f_score[0],
}

export interface CandidateFilter {
  view: CandidateView
  query: string
  industry: string
  chipOnly: boolean
  minTurnover: number // 元；基本面名單沒有成交值，不套用
  sort: SortKey
  desc: boolean
}

export function selectCandidates(stocks: Candidate[], { view, query, industry, chipOnly, minTurnover, sort, desc }: CandidateFilter) {
  const text = query.trim().toLowerCase()
  const value = SORT_VALUE[sort]
  return stocks
    .filter((stock) => inView(stock, view)
      && (!text || stock.ticker.toLowerCase().includes(text) || stock.name.toLowerCase().includes(text))
      && (!industry || stock.industry === industry)
      && (!chipOnly || stock.chip.some((signal) => signal.positive))
      && (view === "fundamental" || stock.tech!.turnover >= minTurnover))
    .sort((a, b) => {
      const [x, y] = [value(a), value(b)]
      if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1 // 沒有數字的永遠排最後
      return (x < y ? -1 : x > y ? 1 : 0) * (desc ? -1 : 1)
    })
}
