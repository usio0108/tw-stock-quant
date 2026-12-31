import type { Metadata } from "next"
import Link from "next/link"
import { ChevronRight, CircleDashed, FlaskConical } from "lucide-react"
import { Panel } from "@/components/panel"
import { requireAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { PaperAccount, PaperReport } from "@/lib/types"
import { changeColor, changeTone, cn, formatDate } from "@/lib/utils"
import { AdminHeader } from "../admin-header"
import { AutoRefresh } from "../auto-refresh"
import { PaperChart } from "./paper-chart"
import { ACCOUNTS, Balance, bySlot, curves, EngineAlert, FOCUS, percent, Problems, type Slot, Totals } from "./shared"

export const metadata: Metadata = { title: "模擬交易｜台股分析" }

const ORDER_STATUS = { pending: "（掛單中）", filled: "（已成交）", cancelled: "（已取消）", expired: "（沒買賣到）" }
const TRIAL_DAYS = 20 // 前 20 個交易日只檢查系統，不判斷好壞

function Verdict({ accounts, started }: { accounts: Map<Slot, PaperAccount>; started: boolean }) {
  const main = accounts.get("agent") ?? accounts.get("catalyst") ?? accounts.get("rule") ?? accounts.get("benchmark")
  if (!started || main?.return_pct == null) {
    return (
      <section aria-labelledby="verdict" className="surface px-5 py-5 md:px-6">
        <h2 id="verdict" className="flex items-center gap-2.5 text-xl font-semibold text-white">
          <CircleDashed size={20} aria-hidden="true" className="text-sky-400" />{accounts.size ? "等第一次收盤結算" : "還沒開始交易"}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-zinc-300">
          {accounts.size ? "帳戶已經開立，隔天凌晨會算出第一筆報酬率。" : "四個帳戶會同一天、各用 100 萬元開始。開始買進後，這裡會畫出報酬率曲線。"}
        </p>
      </section>
    )
  }
  const label = ACCOUNTS.find((item) => accounts.get(item.kind) === main)!.label
  const rivals = ([[main === accounts.get("agent") ? accounts.get("catalyst")?.return_pct : null, " AI 催化劑 "], [main.kind === "rule" ? null : accounts.get("rule")?.return_pct, "投資策略"], [main.market_pct, "一直持有 0050 "]] as const).flatMap(([other, name]) => {
    if (other == null) return []
    const gap = main.return_pct! - other
    return [Math.abs(gap) < 0.005 ? `和${name}一樣` : `${gap > 0 ? "領先" : "落後"}${name} ${Math.abs(gap).toFixed(2)} 個百分點`]
  })
  return (
    <section aria-labelledby="verdict" className="surface px-5 py-5 md:px-6">
      <h2 id="verdict" className="text-xl font-semibold leading-snug text-white">
        {label}總報酬率 <span className={cn("tabular-nums", changeColor(main.return_pct))}>{percent(main.return_pct)}</span>
        {rivals.length > 0 && <span className="font-normal text-zinc-200">，{rivals.join("，")}</span>}
      </h2>
      <p className="mt-1.5 text-sm text-zinc-400">
        {main.days < TRIAL_DAYS ? `試跑第 ${main.days} 個交易日，滿 ${TRIAL_DAYS} 日前只檢查系統，還不能判斷好壞。` : `已經 ${main.days} 個交易日。幾個月的成績仍可能只是運氣。`}
        {main.as_of && `　收盤資料 ${formatDate(main.as_of)}`}
      </p>
    </section>
  )
}

function AccountCard({ item, account, initial }: {
  item: (typeof ACCOUNTS)[number]; account?: PaperAccount; initial: number
}) {
  const Icon = item.icon
  const settled = account?.return_pct != null
  return (
    <article className="surface group relative flex flex-col px-5 pb-4 pt-4 transition-[filter] hover:brightness-115">
      <div className="flex items-center gap-2.5">
        <span className="flex size-8 items-center justify-center rounded-lg" style={{ background: `${item.color}26`, color: item.color }}><Icon size={17} aria-hidden="true" /></span>
        <h2 className="font-medium text-zinc-100"><Link href={`/admin/paper/${item.kind}`} className={cn("after:absolute after:inset-0 after:rounded-2xl", FOCUS)}>{item.label}</Link></h2>
        {settled
          ? <span className={cn("ml-auto rounded-full px-2.5 py-0.5 text-[0.8125rem] tabular-nums", changeTone(account.day_change_pct))}>當日 {percent(account.day_change_pct)}</span>
          : <span className="ml-auto rounded-full bg-zinc-400/10 px-2.5 py-0.5 text-[0.8125rem] text-zinc-300">{account ? "等第一次結算" : "還沒開戶"}</span>}
      </div>
      <Balance account={account} initial={initial} />
      {account && <dl className="relative mt-5 space-y-2 border-t border-white/7 pt-4"><Totals account={account} /></dl>}
      {account && account.orders.length > 0 && (
        <p className="mt-4 text-[0.8125rem] leading-relaxed text-zinc-300">
          <span className="text-zinc-400">今日委託　</span>
          {account.orders.map((order) => `${order.side === "buy" ? "買" : "賣"}${order.name}${ORDER_STATUS[order.status]}`).join("、")}
        </p>
      )}
      <div className="mt-auto pt-5"><p className="flex items-center gap-1 border-t border-white/7 pt-3.5 text-[0.8125rem] text-zinc-400 group-hover:text-zinc-100">
        買賣邏輯與交易紀錄<ChevronRight size={15} aria-hidden="true" className="ml-auto" />
      </p></div>
    </article>
  )
}

export default async function PaperPage() {
  await requireAdmin()
  const report = await fetchFromDataService<PaperReport>("/admin/paper").catch(() => null)
  const accounts = bySlot(report?.accounts)
  const lines = curves(accounts, ["agent", "catalyst", "rule", "benchmark"])

  return (
    <>
      <AdminHeader current="/admin/paper" />
      <AutoRefresh />
      <div className="mx-auto max-w-[80rem] space-y-4 px-4 pb-10 pt-4 md:px-6">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="text-xl font-semibold text-white">模擬交易</h1>
          <span className="flex items-center gap-1.5 rounded-full bg-sky-400/12 px-2.5 py-0.5 text-[0.8125rem] text-sky-300"><FlaskConical size={13} aria-hidden="true" />假錢，不會真的下單</span>
        </div>
        {!report ? <p role="alert" className="surface px-4 py-4 text-sm text-amber-300">暫時無法取得模擬帳戶，資料服務可能正在重新啟動。</p> : (
          <>
            <EngineAlert message={report.engine_alert} />
            <Problems accounts={report.accounts} />
            <section aria-label="四個帳戶" className="grid gap-4 lg:grid-cols-2">
              {ACCOUNTS.map((item) => (
                <AccountCard key={item.kind} item={item} account={accounts.get(item.kind)}
                  initial={accounts.get(item.kind)?.initial_cents ?? report.rules.initial_cents} />
              ))}
            </section>
            <Verdict accounts={accounts} started={lines.length > 0} />
            {lines.length > 0 && <Panel title="總報酬率比較" note="從第一次買進開始，每天收盤後更新"><PaperChart lines={lines} /></Panel>}
          </>
        )}
      </div>
    </>
  )
}
