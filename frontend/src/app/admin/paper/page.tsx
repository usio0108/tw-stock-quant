import type { Metadata } from "next"
import Link from "next/link"
import { ChevronRight, CircleDashed, FlaskConical } from "lucide-react"
import { Panel } from "@/components/panel"
import { requireAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { PaperAccount, PaperKind, PaperReport } from "@/lib/types"
import { changeColor, changeTone, cn, formatDate } from "@/lib/utils"
import { AdminHeader } from "../admin-header"
import { AutoRefresh } from "../auto-refresh"
import { PaperChart } from "./paper-chart"
import { ACCOUNTS, curves, FOCUS, money, percent, Problems, signed, Stat } from "./shared"

export const metadata: Metadata = { title: "模擬交易｜台股分析" }

const TRIAL_DAYS = 20 // 前 20 個交易日只檢查系統，不判斷好壞

function Verdict({ accounts, started }: { accounts: Map<PaperKind, PaperAccount>; started: boolean }) {
  const main = accounts.get("intraday") ?? accounts.get("preopen") ?? accounts.get("rule")
  if (!started || main?.return_pct == null) {
    return (
      <section aria-labelledby="verdict" className="surface px-5 py-5 md:px-6">
        <h2 id="verdict" className="flex items-center gap-2.5 text-xl font-semibold text-white">
          <CircleDashed size={20} aria-hidden="true" className="text-sky-400" />{accounts.size ? "等第一次收盤結算" : "還沒開始交易"}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-zinc-300">
          {accounts.size ? "帳戶已經開立，隔天凌晨會算出第一筆報酬率。" : "三個帳戶會同一天、各用 10 萬元開始。開始買進後，這裡會畫出報酬率曲線。"}
        </p>
      </section>
    )
  }
  const label = ACCOUNTS.find((item) => item.kind === main.kind)!.label
  const rivals = ([["preopen", "只看開盤前"], ["benchmark", " 0050"]] as const).flatMap(([kind, name]) => {
    const other = accounts.get(kind)?.return_pct
    if (kind === main.kind || other == null) return []
    const gap = main.return_pct! - other
    return [Math.abs(gap) < 0.005 ? `和${name}一樣` : `${gap > 0 ? "領先" : "落後"}${name} ${Math.abs(gap).toFixed(2)} 個百分點`]
  })
  return (
    <section aria-labelledby="verdict" className="surface px-5 py-5 md:px-6">
      <h2 id="verdict" className="text-xl font-semibold leading-snug text-white">
        {label}目前 <span className={cn("tabular-nums", changeColor(main.return_pct))}>{percent(main.return_pct)}</span>
        {rivals.length > 0 && <span className="font-normal text-zinc-200">，{rivals.join("，")}</span>}
      </h2>
      <p className="mt-1.5 text-sm text-zinc-400">
        {main.days < TRIAL_DAYS ? `試跑第 ${main.days} 個交易日，滿 ${TRIAL_DAYS} 日前只檢查系統，還不能判斷好壞。` : `已經 ${main.days} 個交易日。幾個月的成績仍可能只是運氣。`}
        {main.as_of && `　收盤資料 ${formatDate(main.as_of)}`}
      </p>
    </section>
  )
}

function AccountCard({ item, account, benchmark, initial }: {
  item: (typeof ACCOUNTS)[number]; account?: PaperAccount; benchmark?: PaperAccount; initial: number
}) {
  const Icon = item.icon
  const settled = account?.return_pct != null
  const result = account?.return_pct ?? 0 // 還沒開戶或還沒結算就是沒賺沒賠，另有標籤說明
  const gap = settled && benchmark?.return_pct != null ? result - benchmark.return_pct : null
  return (
    <article className="surface group relative flex flex-col px-5 pb-4 pt-4 transition-[filter] hover:brightness-115">
      <div className="flex items-center gap-2.5">
        <span className="flex size-8 items-center justify-center rounded-lg" style={{ background: `${item.color}26`, color: item.color }}><Icon size={17} aria-hidden="true" /></span>
        <h2 className="font-medium text-zinc-100"><Link href={`/admin/paper/${item.kind}`} className={cn("after:absolute after:inset-0 after:rounded-2xl", FOCUS)}>{item.label}</Link></h2>
        {settled
          ? <span className={cn("ml-auto rounded-full px-2.5 py-0.5 text-[0.8125rem] tabular-nums", changeTone(account.day_change_pct))}>當日 {percent(account.day_change_pct)}</span>
          : <span className="ml-auto rounded-full bg-zinc-400/10 px-2.5 py-0.5 text-[0.8125rem] text-zinc-300">{account ? "等第一次結算" : "還沒開戶"}</span>}
      </div>
      <p className={cn("mt-6 text-[2.75rem] font-semibold leading-none tracking-[-0.03em] tabular-nums", result ? changeColor(result) : "text-zinc-100")}>{percent(result)}</p>
      <p className="mt-2.5 text-sm tabular-nums text-zinc-400">
        {settled ? `${signed((account.equity_cents! - account.initial_cents) / 100, 0).replace(/\B(?=(\d{3})+$)/g, ",")} 元・目前 ${money(account.equity_cents! / 100)} 元` : `起始資金 ${money(initial / 100)} 元`}
      </p>
      {settled && (
        <dl className="relative mt-5 space-y-2 border-t border-white/7 pt-4">
          <Stat name="和 0050 差距" help="報酬率減掉 0050 的報酬率，單位是百分點。正數代表贏過大盤。"><span className={changeColor(gap)}>{gap == null ? "—" : signed(gap)}</span></Stat>
          <Stat name="最大跌幅" help="從最高點算起，最多跌掉多少。越接近 0 越穩。">{percent(account.max_drawdown_pct)}</Stat>
        </dl>
      )}
      <p className="mt-5 flex items-center gap-1 border-t border-white/7 pt-3.5 text-[0.8125rem] text-zinc-400 group-hover:text-zinc-100">
        買賣邏輯與交易紀錄<ChevronRight size={15} aria-hidden="true" className="ml-auto" />
      </p>
    </article>
  )
}

export default async function PaperPage() {
  await requireAdmin()
  const report = await fetchFromDataService<PaperReport>("/admin/paper").catch(() => null)
  const accounts = new Map(report?.accounts.map((account) => [account.kind, account]))
  const lines = curves(accounts, ["intraday", "preopen", "rule", "benchmark"])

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
            <Problems accounts={report.accounts} />
            <section aria-label="三個帳戶" className="grid gap-4 md:grid-cols-3">
              {ACCOUNTS.map((item) => (
                <AccountCard key={item.kind} item={item} account={accounts.get(item.kind)} benchmark={accounts.get("benchmark")}
                  initial={accounts.get(item.kind)?.initial_cents ?? report.rules.initial_cents} />
              ))}
            </section>
            <Verdict accounts={accounts} started={lines.length > 0} />
            {lines.length > 0 && <Panel title="報酬率比較" note="從第一次買進開始，每天收盤後更新"><PaperChart lines={lines} /></Panel>}
          </>
        )}
      </div>
    </>
  )
}
