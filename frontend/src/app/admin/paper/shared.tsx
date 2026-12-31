import type { ReactNode } from "react"
import { Bot, BrainCircuit, CalendarClock, ChartPie, ListChecks, TriangleAlert, type LucideIcon } from "lucide-react"
import { Term } from "@/components/info-popover"
import type { PaperAccount } from "@/lib/types"
import { NEUTRAL } from "@/lib/chart-colors"
import { changeColor, cn, formatDate } from "@/lib/utils"
import type { PaperLine } from "./paper-chart"

export const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"

/** 畫面上的一個帳戶；還沒開戶的策略帳戶也佔一格 */
export interface View { id: string; label: string; how: string; color: string; dashed: boolean; icon: LucideIcon; account?: PaperAccount }

// 帳戶顏色避開紅綠（漲跌專用）；三個彩色通過色盲檢查，第四個用近白色靠明暗分辨。再多就沒有分得出來的顏色，之後新增的帳戶用同樣四色加虛線
const AGENTS = [
  { version: "claude-manual", label: "AI 全面分析", how: "AI 參考系統裡所有資料，自己決定買賣", color: "#3987e5", icon: BrainCircuit },
  { version: "claude-catalyst", label: "AI 催化劑", how: "AI 照觀察名單規則，找近期有催化劑、法人在買的股票", color: "#e4e4e7", icon: CalendarClock },
]
const AUTOMATIC = [
  { kind: "rule", label: "投資策略", how: "只照我們設計的投資策略買賣", color: "#d55181", icon: ListChecks },
  { kind: "benchmark", label: "只買 0050", how: "只能買賣 0050，照季線決定持有或空手", color: "#c98500", icon: ChartPie },
] as const
const COLORS = ["#3987e5", "#e4e4e7", "#d55181", "#c98500"]

/** AI 帳戶在前，依開戶順序；自動執行的兩個固定在後 */
export function viewsOf(accounts: PaperAccount[] = []): View[] {
  return [
    ...accounts.filter((account) => account.kind === "agent").map((account): View => {
      const known = AGENTS.find(({ version }) => account.strategy_version.startsWith(version))
      return { id: String(account.id), account, dashed: !known, ...(known ?? { label: account.name, how: "AI 照這個帳戶自己的策略買賣", color: COLORS[account.id % COLORS.length], icon: Bot }) }
    }),
    ...AUTOMATIC.map(({ kind, ...look }): View => ({ id: kind, dashed: false, ...look, account: accounts.find((account) => account.kind === kind) })),
  ]
}

export const signed = (value: number, digits = 2) => `${value > 0 ? "+" : ""}${value.toFixed(digits)}`
export const percent = (value: number | null | undefined, digits = 2) => value == null ? "—" : `${signed(value, digits)}%`
export const money = (value: number) => Math.round(value).toLocaleString("en-US")

/** 有買進紀錄的帳戶才有曲線；再加一條同期間一直持有 0050 的灰線當大盤 */
export function curves(views: View[]): PaperLine[] {
  const lines = views.flatMap(({ id, label, color, dashed, account }) => account?.curve.length ? [{ id, label, color, dashed, points: account.curve }] : [])
  const market = views.map(({ account }) => account?.market_curve ?? []).reduce((a, b) => (b.length > a.length ? b : a), [])
  return lines.length && market.length ? [...lines, { id: "market", label: "0050 一直持有", color: NEUTRAL, dashed: false, points: market }] : lines
}

/** 左邊是戶頭裡的現金，右邊是持股的未實現損益；紅賺綠賠，沒有持股是灰色 */
export function Balance({ account, initial }: { account?: PaperAccount; initial: number }) {
  const pct = account ? account.unrealized_pct : 0
  const profit = (account?.unrealized_cents ?? 0) / 100
  return (
    <div className="mt-5 flex items-start justify-between gap-x-3">
      <div className="whitespace-nowrap tabular-nums">
        <p className="text-[0.8125rem] text-zinc-400">戶頭現金</p>
        <p className="mt-2 text-[1.8125rem] font-semibold leading-none tracking-[-0.03em] text-white">
          {money((account?.cash_cents ?? initial) / 100)}<span className="ml-1.5 text-sm font-normal tracking-normal text-zinc-400">元</span>
        </p>
      </div>
      <div className={cn("whitespace-nowrap text-right tabular-nums", changeColor(pct))}>
        <p className="text-[0.8125rem] text-zinc-400">未實現損益</p>
        <p className="mt-2 text-xl font-semibold leading-none">{percent(pct)}</p>
        {profit !== 0 && <p className="mt-1.5 text-[0.8125rem] leading-none">{profit > 0 ? "+" : "−"}{money(Math.abs(profit))} 元</p>}
      </div>
    </div>
  )
}

/** 現金加持股；用來比較帳戶之間誰賺得多 */
export function Totals({ account }: { account: PaperAccount }) {
  return (
    <>
      <Stat name="持股市值" help="手上股票現在值多少錢。開盤後用即時價，沒有即時價時用最近一次收盤價。">{account.holdings_cents == null ? "—" : `${money(account.holdings_cents / 100)} 元`}</Stat>
      <Stat name="總報酬率" help="現金加持股，和起始資金相比。已實現和未實現的賺賠、費用都算在內，每天收盤後更新。"><span className={changeColor(account.return_pct)}>{percent(account.return_pct)}</span></Stat>
      <Stat name="和大盤差距" help="總報酬率減掉同期間一直持有 0050 的報酬率，單位是百分點。正數代表贏過大盤。">
        {account.return_pct == null || account.market_pct == null ? "—" : <span className={changeColor(account.return_pct - account.market_pct)}>{signed(account.return_pct - account.market_pct)}</span>}
      </Stat>
    </>
  )
}

export function Stat({ name, help, children }: { name: string; help?: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-[0.8125rem] text-zinc-400">{help ? <Term help={help}>{name}</Term> : name}</dt>
      <dd className="text-sm tabular-nums text-zinc-100">{children}</dd>
    </div>
  )
}

export function EngineAlert({ message }: { message: string | null }) {
  return message && <p role="alert" className="flex items-center gap-2 rounded-2xl border border-amber-400/40 bg-amber-400/10 px-5 py-4 text-sm font-medium text-amber-300"><TriangleAlert size={18} aria-hidden="true" className="shrink-0" />{message}</p>
}

export function Problems({ views }: { views: View[] }) {
  const frozen = views.flatMap(({ label, account }) => account?.frozen.map((item) => ({ ...item, account: label })) ?? [])
  if (!frozen.length) return null
  return (
    <section aria-labelledby="problems" className="rounded-2xl border border-amber-400/40 bg-amber-400/10 px-5 py-4">
      <h2 id="problems" className="flex items-center gap-2 font-semibold text-amber-300"><TriangleAlert size={18} aria-hidden="true" />{frozen.length} 檔持股要人工確認，已暫停買賣</h2>
      <ul className="mt-2 space-y-1 text-sm text-zinc-200">
        {frozen.map((item) => <li key={`${item.account}${item.ticker}`}>{item.account}・{item.name} {item.ticker}：{item.reason}（{formatDate(item.since)}）</li>)}
      </ul>
    </section>
  )
}
