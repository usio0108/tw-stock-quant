import type { Metadata } from "next"
import type { ReactNode } from "react"
import Link from "next/link"
import { notFound } from "next/navigation"
import { ArrowDownRight, ArrowUpRight, Ban, ChevronDown, ChevronLeft, Coins, NotebookPen, Wrench, type LucideIcon } from "lucide-react"
import { Panel } from "@/components/panel"
import { requireAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { PaperAccount, PaperEvent, PaperHolding, PaperOrder, PaperReport } from "@/lib/types"
import { changeColor, cn, formatDate, formatTimeShort } from "@/lib/utils"
import { AdminHeader } from "../../admin-header"
import { AutoRefresh } from "../../auto-refresh"
import { PaperChart } from "../paper-chart"
import { ACCOUNTS, Balance, bySlot, curves, EngineAlert, FOCUS, money, percent, Problems, Stat, Totals } from "../shared"

export const metadata: Metadata = { title: "模擬帳戶｜台股分析" }

const CELL = "whitespace-nowrap px-2.5 py-3 text-right tabular-nums"

function Holdings({ rows }: { rows: PaperHolding[] }) {
  if (!rows.length) return <p className="px-4 pb-5 pt-3 text-sm text-zinc-400">目前全部是現金，沒有持股。</p>
  return (
    <>
      <ul className="divide-y divide-white/6 px-4 pb-2 md:hidden">
        {rows.map((row) => (
          <li key={row.ticker} className="py-3">
            <div className="flex items-baseline justify-between gap-3">
              <Link href={`/stock/${row.ticker}`} className={cn("font-medium text-zinc-100 hover:underline", FOCUS)}>{row.name}<span className="ml-1.5 text-[0.8125rem] font-normal text-zinc-400">{row.ticker}</span></Link>
              <span className={cn("tabular-nums", changeColor(row.return_pct))}>{percent(row.return_pct)}</span>
            </div>
            <p className="mt-1 text-[0.8125rem] tabular-nums text-zinc-400">{row.shares.toLocaleString()} 股・成本 {row.average_cost}・收盤 {row.price ?? "—"}・占 {row.weight_pct?.toFixed(1) ?? "—"}%</p>
            <p className="mt-0.5 text-[0.8125rem] text-zinc-400"><StopText row={row} /></p>
          </li>
        ))}
      </ul>
      <div className="hidden overflow-x-auto md:block"><table className="w-full text-sm">
        <thead className="text-[0.8125rem] text-zinc-400">
          <tr className="border-b border-white/7">
            <th scope="col" className="px-4 py-2 text-left font-normal">股票</th>
            {["股數", "平均成本", "收盤價", "報酬率", "占比"].map((name) => <th key={name} scope="col" className="px-2.5 py-2 text-right font-normal">{name}</th>)}
            <th scope="col" className="px-4 py-2 text-right font-normal">狀態</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/6">
          {rows.map((row) => (
            <tr key={row.ticker} className="hover:bg-white/3">
              <th scope="row" className="whitespace-nowrap px-4 py-3 text-left font-medium text-zinc-100"><Link href={`/stock/${row.ticker}`} className={cn("hover:underline", FOCUS)}>{row.name}</Link><span className="ml-1.5 text-[0.8125rem] font-normal text-zinc-400">{row.ticker}</span></th>
              <td className={CELL}>{row.shares.toLocaleString()}</td>
              <td className={CELL}>{row.average_cost.toFixed(2)}</td>
              <td className={CELL}>{row.price?.toFixed(2) ?? "—"}</td>
              <td className={cn(CELL, "font-medium", changeColor(row.return_pct))}>{percent(row.return_pct)}</td>
              <td className={CELL}>{row.weight_pct?.toFixed(1) ?? "—"}%</td>
              <td className="whitespace-nowrap px-4 py-3 text-right text-[0.8125rem] text-zinc-400"><StopText row={row} /></td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </>
  )
}

function StopText({ row }: { row: PaperHolding }) {
  if (row.frozen) return <span className="text-amber-300">暫停買賣</span>
  const wait = row.sellable === 0 ? "今天不能賣・" : ""
  if (row.price == null) return `${wait}沒有收盤價`
  if (row.stop_distance_pct == null) return row.sellable === 0 ? "今天不能賣" : "可以賣"
  return row.stop_distance_pct <= 0 ? <span className="text-amber-300">{wait}已跌破停損價</span> : `${wait}再跌 ${row.stop_distance_pct.toFixed(1)}% 停損`
}

const EVENTS: Record<Exclude<PaperEvent["kind"], "decision">, { label: string; icon: LucideIcon }> = {
  buy: { label: "買進", icon: ArrowDownRight }, sell: { label: "賣出", icon: ArrowUpRight },
  dividend: { label: "股利入帳", icon: Coins }, adjustment: { label: "人工調整", icon: Wrench },
}

function Timeline({ events }: { events: PaperEvent[] }) {
  if (!events.length) return <p className="px-4 pb-5 pt-3 text-sm text-zinc-400">還沒有決策或交易紀錄。</p>
  return (
    <ol className="max-h-[32rem] overflow-y-auto px-4 pb-4 pt-2">
      {events.map((event, index) => {
        const decision = event.kind === "decision"
        const Icon = decision ? (event.rejected ? Ban : NotebookPen) : EVENTS[event.kind].icon
        const title = decision
          ? `${event.phase === "preopen" ? "開盤前計畫" : "盤中決策"}${event.rejected ? "被拒絕" : ""}`
          : `${EVENTS[event.kind].label} ${event.name}${event.shares ? ` ${event.shares.toLocaleString()} 股` : ""}`
        return (
          <li key={index} className="relative flex gap-3 pb-4 last:pb-0">
            {index < events.length - 1 && <span aria-hidden="true" className="absolute left-[0.8125rem] top-8 h-[calc(100%-2rem)] w-px bg-white/8" />}
            <span className={cn("mt-0.5 flex size-[1.625rem] shrink-0 items-center justify-center rounded-full bg-white/6", decision ? event.rejected ? "text-amber-300" : "text-sky-400" : "text-zinc-200")}><Icon size={14} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                <span className="font-medium text-zinc-100">{title}{!decision && event.price != null && <span className="ml-1.5 font-normal tabular-nums text-zinc-300">@ {event.price}</span>}</span>
                <time dateTime={event.at} className="text-[0.8125rem] tabular-nums text-zinc-400">{event.kind === "dividend" ? formatDate(event.at.slice(5, 10)) : formatTimeShort(event.at)}</time>
              </p>
              {decision && event.thesis_holds != null && <p className="mt-0.5 text-[0.8125rem] text-zinc-300">早上的理由{event.thesis_holds ? "仍成立" : "不成立了"}</p>}
              {event.text && <p className="mt-0.5 text-[0.8125rem] leading-relaxed text-zinc-400">{event.text}</p>}
              {event.kind === "dividend" && <p className="mt-0.5 text-[0.8125rem] tabular-nums text-zinc-400">{money(event.cash)} 元</p>}
              {decision && event.rejected && <p className="mt-0.5 text-[0.8125rem] text-amber-300">{event.rejected}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

const ORDER_STATUS: Record<PaperOrder["status"], { label: string; tone: string }> = {
  pending: { label: "掛單中", tone: "bg-sky-400/12 text-sky-300" }, filled: { label: "已成交", tone: "bg-white/10 text-zinc-100" },
  cancelled: { label: "已取消", tone: "bg-zinc-400/10 text-zinc-400" }, expired: { label: "收盤失效", tone: "bg-zinc-400/10 text-zinc-400" },
}

function Orders({ orders, automatic }: { orders: PaperOrder[]; automatic: boolean }) {
  if (!orders.length) return <p className="px-4 pb-5 pt-2 text-sm text-zinc-400">今天還沒有委託。{automatic && "這個帳戶每個交易日 09:05 自動決定，沒有要買賣時，原因會寫在交易紀錄。"}</p>
  return (
    <ul className="divide-y divide-white/6 px-4 pb-2">
      {orders.map((order) => (
        <li key={order.id} className="py-3">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
            <span className="font-medium text-zinc-100">{order.side === "buy" ? "買進" : "賣出"} {order.name}<span className="ml-1.5 text-[0.8125rem] font-normal text-zinc-400">{order.ticker}</span></span>
            <span className="tabular-nums text-zinc-200">{order.board === "lot" ? `${order.shares / 1000} 張` : `${order.shares} 股（零股）`}</span>
            <span className="tabular-nums text-zinc-300">{order.side === "buy" ? "最高" : "最低"} {order.limit} 元</span>
            <span className={cn("ml-auto rounded-full px-2.5 py-0.5 text-[0.8125rem]", ORDER_STATUS[order.status].tone)}>
              {ORDER_STATUS[order.status].label}{order.filled > 0 && order.filled < order.shares && `，已成交 ${order.filled.toLocaleString()} 股`}
            </span>
          </div>
          <p className="mt-1 text-[0.8125rem] leading-relaxed text-zinc-400">{order.reason}</p>
        </li>
      ))}
    </ul>
  )
}

function Logic({ account }: { account?: PaperAccount }) {
  if (!account) return <p className="px-4 pb-5 pt-2 text-sm leading-relaxed text-zinc-300">策略還沒決定。開戶時會寫下買進邏輯、賣出邏輯、停損與單股上限，之後要改就開新帳戶，成績才不會混在一起。</p>
  const blocks: [string, ReactNode][] = [
    ["什麼時候買", account.buy_logic], ["什麼時候賣", account.sell_logic],
    ["停損", account.stop_loss == null ? "沒有固定停損，由策略決定" : `跌破平均成本 ${+(account.stop_loss * 100).toFixed(1)}% 自動賣出`],
    ["單股上限", account.max_weight == null ? "不設上限" : `總資產的 ${+(account.max_weight * 100).toFixed(1)}%`],
  ]
  return (
    <dl className="grid gap-x-8 gap-y-4 px-4 pb-5 pt-2 text-sm leading-relaxed md:grid-cols-2">
      {blocks.map(([name, text]) => <div key={name}><dt className="text-[0.8125rem] text-zinc-400">{name}</dt><dd className="mt-0.5 whitespace-pre-line text-zinc-100">{text}</dd></div>)}
    </dl>
  )
}

function Rules({ rules }: { rules: PaperReport["rules"] }) {
  return (
    <details className="surface group">
      <summary className={cn("flex min-h-12 cursor-pointer list-none items-center rounded-2xl px-4 text-[0.9375rem] font-semibold text-zinc-100 [&::-webkit-details-marker]:hidden", FOCUS)}>
        共同交易規則<ChevronDown size={16} aria-hidden="true" className="ml-auto text-zinc-400 transition-transform group-open:rotate-180" />
      </summary>
      <ul className="list-disc space-y-1.5 pb-5 pl-9 pr-4 pt-1 text-sm leading-relaxed text-zinc-300">
        <li>每個帳戶 {money(rules.initial_cents / 100)} 元開始，中途不加錢。</li>
        <li>錢夠買一張就只買整張，不夠才買零股。整張不限檔數，零股最多 {rules.max_odd_tickers} 檔。只買 0050 的帳戶會連零股一起買滿。</li>
        <li>當天買進的股票，當天不能賣。</li>
        <li>手續費買賣各 {rules.commission_ppm / 10_000}%，最低 {rules.min_fee_cents / 100} 元；賣出再收證交稅 {rules.tax_ppm / 10_000}%。</li>
      </ul>
    </details>
  )
}

export default async function PaperAccountPage({ params }: { params: Promise<{ kind: string }> }) {
  await requireAdmin()
  const { kind } = await params
  const item = ACCOUNTS.find((entry) => entry.kind === kind)
  if (!item) notFound()
  const report = await fetchFromDataService<PaperReport>("/admin/paper").catch(() => null)
  const accounts = bySlot(report?.accounts)
  const account = accounts.get(item.kind)
  const own = curves(accounts, [item.kind])
  const Icon = item.icon

  return (
    <>
      <AdminHeader current="/admin/paper" />
      <AutoRefresh />
      <div className="mx-auto max-w-[80rem] space-y-4 px-4 pb-10 pt-2 md:px-6">
        <Link href="/admin/paper" className={cn("-ml-1 inline-flex h-11 items-center gap-1 rounded-lg pr-2 text-sm text-zinc-400 hover:text-white", FOCUS)}><ChevronLeft size={16} aria-hidden="true" />四個帳戶</Link>
        {!report ? <p role="alert" className="surface px-4 py-4 text-sm text-amber-300">暫時無法取得模擬帳戶，資料服務可能正在重新啟動。</p> : (
          <>
            {account && <EngineAlert message={report.engine_alert} />}
            {account && <Problems accounts={[account]} />}
            <section aria-labelledby="account" className="surface grid gap-x-10 gap-y-5 px-5 py-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] md:px-6">
              <div>
                <h1 id="account" className="flex items-center gap-2.5 text-lg font-semibold text-white">
                  <span className="flex size-8 items-center justify-center rounded-lg" style={{ background: `${item.color}26`, color: item.color }}><Icon size={17} aria-hidden="true" /></span>{item.label}
                </h1>
                <Balance account={account} initial={account?.initial_cents ?? report.rules.initial_cents} />
                <p className="mt-2.5 text-sm text-zinc-400">{account ? account.as_of ? `收盤資料 ${formatDate(account.as_of)}` : "等第一次收盤結算" : "還沒開戶"}</p>
              </div>
              <dl className="grid content-center gap-x-10 gap-y-2.5 sm:grid-cols-2">
                {account && <Totals account={account} />}
                <Stat name="起始資金">{money((account?.initial_cents ?? report.rules.initial_cents) / 100)} 元</Stat>
                <Stat name="當日漲跌"><span className={changeColor(account?.day_change_pct)}>{percent(account?.day_change_pct)}</span></Stat>
                <Stat name="最大跌幅" help="從最高點算起，最多跌掉多少。越接近 0 越穩。">{percent(account?.max_drawdown_pct)}</Stat>
                <Stat name="費用" help="手續費與稅占起始資金的比例，已經從報酬率扣掉。">{account ? `${account.cost_pct.toFixed(2)}%` : "—"}</Stat>
                <Stat name="交易筆數">{account?.trades ?? "—"}</Stat>
                <Stat name="開始日">{account ? formatDate(account.started_at.slice(0, 10)) : "—"}</Stat>
              </dl>
            </section>
            <Panel title="買賣邏輯" note={account ? `${item.how}・版本 ${account.strategy_version}` : item.how}><Logic account={account} /></Panel>
            {account && <Panel title="今日委託" note="價格到了才會成交，當天有效"><Orders orders={account.orders} automatic={item.kind === "rule" || item.kind === "benchmark"} /></Panel>}
            {own.length > 0 && <Panel title="總報酬率" note="從第一次買進開始"><PaperChart lines={own} /></Panel>}
            {account && (
              <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
                <Panel title="目前持股"><Holdings rows={account.holdings} /></Panel>
                <Panel title="交易紀錄" note="含每次決策的理由"><Timeline events={account.events} /></Panel>
              </div>
            )}
            <Rules rules={report.rules} />
          </>
        )}
      </div>
    </>
  )
}
