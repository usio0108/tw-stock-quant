import type { Metadata } from "next"
import Link from "next/link"
import { ChevronRight, CircleDashed, FlaskConical } from "lucide-react"
import { Panel } from "@/components/panel"
import { requireAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { PaperReport } from "@/lib/types"
import { changeColor, changeTone, cn, formatDate } from "@/lib/utils"
import { AdminHeader } from "../admin-header"
import { AutoRefresh } from "../auto-refresh"
import { PaperChart } from "./paper-chart"
import { Balance, curves, EngineAlert, FOCUS, percent, Problems, Totals, type View, viewsOf } from "./shared"

export const metadata: Metadata = { title: "模擬交易｜台股分析" }

const TRIAL_DAYS = 20 // 前 20 個交易日只檢查系統，不判斷好壞

function Verdict({ views, started }: { views: View[]; started: boolean }) {
  const ranked = views.flatMap((view) => view.account?.return_pct == null ? [] : [{ ...view, account: view.account, pct: view.account.return_pct }]).sort((a, b) => b.pct - a.pct)
  const best = ranked[0]
  if (!started || !best) {
    const opened = views.some(({ account }) => account)
    return (
      <section aria-labelledby="verdict" className="surface px-5 py-3">
        <h2 id="verdict" className="flex items-center gap-2 text-sm font-medium text-zinc-100">
          <CircleDashed size={15} aria-hidden="true" className="text-sky-400" />{opened ? "還沒有第一筆收盤成績" : "還沒開始交易"}
        </h2>
        <p className="mt-0.5 text-[0.8125rem] leading-relaxed text-zinc-400">
          {opened ? "每個交易日收盤後約 13:35 結算。第一次買進那天結算後，這裡會比較各帳戶的報酬率。" : "每個帳戶各用 100 萬元開始。開始買進後，這裡會畫出報酬率曲線。"}
        </p>
      </section>
    )
  }
  const { account, label, pct } = best
  const gap = account.market_pct == null ? null : pct - account.market_pct
  return (
    <section aria-labelledby="verdict" className="surface px-5 py-3">
      <h2 id="verdict" className="text-sm font-medium leading-relaxed text-zinc-100">
        {ranked.length > 1 && "目前最好的是 "}{label}，總報酬率 <span className={cn("tabular-nums", changeColor(pct))}>{percent(pct)}</span>
        {gap != null && <span className="font-normal text-zinc-300">，{Math.abs(gap) < 0.005 ? "和一直持有 0050 一樣" : `${gap > 0 ? "領先" : "落後"}一直持有 0050 ${Math.abs(gap).toFixed(2)} 個百分點`}</span>}
      </h2>
      <p className="mt-0.5 text-[0.8125rem] leading-relaxed text-zinc-400">
        {account.days < TRIAL_DAYS ? `這個帳戶第 ${account.days} 個交易日，滿 ${TRIAL_DAYS} 日前只檢查系統，還不能判斷好壞。` : `已經 ${account.days} 個交易日。幾個月的成績仍可能只是運氣。`}
        {account.as_of && `　收盤資料 ${formatDate(account.as_of)}${account.provisional ? "（暫定，下次開盤前用官方資料校正）" : ""}`}
      </p>
    </section>
  )
}

function AccountCard({ item, initial }: { item: View; initial: number }) {
  const { account } = item
  const Icon = item.icon
  const settled = account?.return_pct != null
  const waiting = account?.orders.filter((order) => order.status === "pending") ?? []
  return (
    <article className="surface group relative flex flex-col px-5 pb-4 pt-4 transition-[filter] hover:brightness-115">
      <div className="flex items-center gap-2.5">
        <span className="flex size-8 items-center justify-center rounded-lg" style={{ background: `${item.color}26`, color: item.color }}><Icon size={17} aria-hidden="true" /></span>
        <h2 className="min-w-0 font-medium text-zinc-100"><Link href={`/admin/paper/${item.id}`} className={cn("after:absolute after:inset-0 after:rounded-2xl", FOCUS)}>{item.label}</Link></h2>
        {settled
          ? <span className={cn("ml-auto shrink-0 rounded-full px-2.5 py-0.5 text-[0.8125rem] tabular-nums", changeTone(account.day_change_pct))}>當日 {percent(account.day_change_pct)}</span>
          : <span className="ml-auto shrink-0 rounded-full bg-zinc-400/10 px-2.5 py-0.5 text-[0.8125rem] text-zinc-300">{account ? "等第一次結算" : "還沒開戶"}</span>}
      </div>
      <Balance account={account} initial={initial} />
      {account && <dl className="relative mt-5 space-y-2 border-t border-white/7 pt-4"><Totals account={account} /></dl>}
      {waiting.length > 0 && (
        <p className="mt-4 text-[0.8125rem] leading-relaxed text-zinc-300">
          <span className="text-zinc-400">掛單中　</span>
          {waiting.map((order) => `${order.side === "buy" ? "買" : "賣"}${order.name}`).join("、")}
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
  const views = viewsOf(report?.accounts)
  const lines = curves(views)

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
            <Problems views={views} />
            <Verdict views={views} started={lines.length > 0} />
            <section aria-label="所有帳戶" className="grid gap-4 lg:grid-cols-2">
              {views.map((item) => <AccountCard key={item.id} item={item} initial={item.account?.initial_cents ?? report.rules.initial_cents} />)}
            </section>
            {lines.length > 0 && <Panel title="總報酬率比較" note="從第一次買進開始，每天收盤後更新"><PaperChart lines={lines} /></Panel>}
          </>
        )}
      </div>
    </>
  )
}
