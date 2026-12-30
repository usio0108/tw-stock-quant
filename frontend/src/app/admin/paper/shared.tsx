import type { ReactNode } from "react"
import { BrainCircuit, ChartPie, ListChecks, TriangleAlert, type LucideIcon } from "lucide-react"
import { Term } from "@/components/info-popover"
import type { PaperAccount, PaperKind } from "@/lib/types"
import { NEUTRAL } from "@/lib/chart-colors"
import { changeColor, cn, formatDate } from "@/lib/utils"
import type { PaperLine } from "./paper-chart"

export const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"

// 帳戶顏色避開紅綠（漲跌專用）；三色通過色盲檢查，圖上另有圖例與數字
export const ACCOUNTS: { kind: PaperKind; label: string; how: string; color: string; icon: LucideIcon }[] = [
  { kind: "agent", label: "AI 全面分析", how: "AI 參考系統裡所有資料，自己決定買賣", color: "#3987e5", icon: BrainCircuit },
  { kind: "rule", label: "投資策略", how: "只照我們設計的投資策略買賣", color: "#d55181", icon: ListChecks },
  { kind: "benchmark", label: "只買 0050", how: "只能買賣 0050，照季線決定持有或空手", color: "#c98500", icon: ChartPie },
]

export const signed = (value: number, digits = 2) => `${value > 0 ? "+" : ""}${value.toFixed(digits)}`
export const percent = (value: number | null | undefined, digits = 2) => value == null ? "—" : `${signed(value, digits)}%`
export const money = (value: number) => Math.round(value).toLocaleString("en-US")

/** 有買進紀錄的帳戶才有曲線；再加一條同期間一直持有 0050 的灰線當大盤 */
export function curves(accounts: Map<PaperKind, PaperAccount>, kinds: PaperKind[]): PaperLine[] {
  const lines = ACCOUNTS.flatMap(({ kind, label, color }) => {
    const points = accounts.get(kind)?.curve
    return kinds.includes(kind) && points?.length ? [{ id: kind, label, color, points }] : []
  })
  const market = kinds.map((kind) => accounts.get(kind)?.market_curve ?? []).reduce((a, b) => (b.length > a.length ? b : a), [])
  return lines.length && market.length ? [...lines, { id: "market", label: "0050 一直持有", color: NEUTRAL, points: market }] : lines
}

/** 餘額為主，右邊是賺賠 %；紅賺綠賠，還沒賺賠是灰色 */
export function Balance({ account, initial }: { account?: PaperAccount; initial: number }) {
  const result = account?.return_pct ?? 0 // 還沒開戶或還沒結算就是沒賺沒賠，另有標籤說明
  const profit = ((account?.equity_cents ?? initial) - initial) / 100
  return (
    <div className="mt-5 flex items-end justify-between gap-x-3">
      <p className="whitespace-nowrap text-[1.8125rem] font-semibold leading-none tracking-[-0.03em] tabular-nums text-white">
        {money((account?.equity_cents ?? initial) / 100)}<span className="ml-1.5 text-sm font-normal tracking-normal text-zinc-400">元</span>
      </p>
      <p className={cn("whitespace-nowrap text-right tabular-nums", changeColor(result))}>
        <span className="block text-xl font-semibold leading-none">{percent(result)}</span>
        {profit !== 0 && <span className="mt-1.5 block text-[0.8125rem] leading-none">{profit > 0 ? "+" : "−"}{money(Math.abs(profit))} 元</span>}
      </p>
    </div>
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

export function Problems({ accounts }: { accounts: PaperAccount[] }) {
  const frozen = accounts.flatMap((account) => account.frozen.map((item) => ({ ...item, account: ACCOUNTS.find(({ kind }) => kind === account.kind)?.label ?? "" })))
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
