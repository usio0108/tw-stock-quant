import type { ReactNode } from "react"
import { Eye, ListChecks, Sunrise, TriangleAlert, type LucideIcon } from "lucide-react"
import { Term } from "@/components/info-popover"
import { NEUTRAL } from "@/lib/chart-colors"
import type { PaperAccount, PaperKind } from "@/lib/types"
import { formatDate } from "@/lib/utils"
import type { PaperLine } from "./paper-chart"

export const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"

// 帳戶顏色避開紅綠（漲跌專用）；三色通過色盲檢查，圖上另有圖例與數字
export const ACCOUNTS: { kind: Exclude<PaperKind, "benchmark">; label: string; how: string; color: string; icon: LucideIcon }[] = [
  { kind: "intraday", label: "盤中觀察", how: "AI 開盤前決定，盤中再看走勢調整", color: "#3987e5", icon: Eye },
  { kind: "preopen", label: "只看開盤前", how: "同一個 AI，開盤後就不再改", color: "#c98500", icon: Sunrise },
  { kind: "rule", label: "照規則買", how: "照選股規則買，不經過 AI", color: "#d55181", icon: ListChecks },
]

export const signed = (value: number, digits = 2) => `${value > 0 ? "+" : ""}${value.toFixed(digits)}`
export const percent = (value: number | null | undefined, digits = 2) => value == null ? "—" : `${signed(value, digits)}%`
export const money = (value: number) => Math.round(value).toLocaleString("en-US")

/** 有買進紀錄的帳戶才有曲線 */
export function curves(accounts: Map<PaperKind, PaperAccount>, kinds: PaperKind[]): PaperLine[] {
  return [...ACCOUNTS, { kind: "benchmark" as const, label: "0050", color: NEUTRAL }].flatMap(({ kind, label, color }) => {
    const points = accounts.get(kind)?.curve
    return kinds.includes(kind) && points?.length ? [{ id: kind, label, color, dashed: kind === "benchmark", points }] : []
  })
}

export function Stat({ name, help, children }: { name: string; help?: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-[0.8125rem] text-zinc-400">{help ? <Term help={help}>{name}</Term> : name}</dt>
      <dd className="text-sm tabular-nums text-zinc-100">{children}</dd>
    </div>
  )
}

export function Problems({ accounts }: { accounts: PaperAccount[] }) {
  const frozen = accounts.flatMap((account) => account.frozen.map((item) => ({ ...item, account: ACCOUNTS.find(({ kind }) => kind === account.kind)?.label ?? "0050 基準" })))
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
