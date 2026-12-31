import type { Metadata } from "next"
import type { ReactNode } from "react"
import Link from "next/link"
import { notFound } from "next/navigation"
import { ArrowDownRight, ArrowUpRight, Ban, ChevronDown, ChevronLeft, Coins, NotebookPen, Wrench, type LucideIcon } from "lucide-react"
import { Panel } from "@/components/panel"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { requireAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { PaperAccount, PaperActivity, PaperEvent, PaperHolding, PaperOrder, PaperReport } from "@/lib/types"
import { changeColor, cn, formatDate, formatTimeShort } from "@/lib/utils"
import { AdminHeader } from "../../admin-header"
import { AutoRefresh } from "../../auto-refresh"
import { PaperChart } from "../paper-chart"
import { Balance, curves, EngineAlert, FOCUS, money, percent, Problems, Stat, Totals, viewsOf } from "../shared"

export const metadata: Metadata = { title: "模擬帳戶｜台股分析" }

const sharesText = (shares: number) => shares % 1000 ? `${shares.toLocaleString()} 股` : `${shares / 1000} 張`

/** 上面是主要數字，下面是對照用的數字 */
function Figure({ name, value, below, tone, className }: { name: string; value: string; below: string; tone?: string; className?: string }) {
  return (
    <div className={cn("whitespace-nowrap tabular-nums md:text-right", className)}>
      <dt className="text-[0.8125rem] text-zinc-400">{name}</dt>
      <dd className={cn("mt-0.5 text-base font-medium text-zinc-100", tone)}>{value}</dd>
      <dd className={cn("text-[0.8125rem] text-zinc-400", tone)}>{below}</dd>
    </div>
  )
}

function Holdings({ rows }: { rows: PaperHolding[] }) {
  if (!rows.length) return <p className="px-4 pb-5 pt-3 text-sm text-zinc-400">目前全部是現金，沒有持股。</p>
  return (
    <ul className="divide-y divide-white/6 px-4 pb-2">
      {rows.map((row) => (
        <li key={row.ticker} className="grid gap-x-6 gap-y-3 py-4 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] md:items-center">
          <div>
            <Link href={`/stock/${row.ticker}`} className={cn("text-base font-medium text-zinc-100 hover:underline", FOCUS)}>{row.name}<span className="ml-1.5 text-[0.8125rem] font-normal text-zinc-400">{row.ticker}</span></Link>
            <p className="mt-0.5 text-sm tabular-nums text-zinc-200">{sharesText(row.shares)}</p>
            <Status row={row} />
          </div>
          <dl className="grid grid-cols-3 gap-x-3">
            <Figure name={row.is_live ? "現價" : row.frozen ? "估價" : "收盤價"} value={row.price?.toFixed(2) ?? "—"} below={`成本 ${row.average_cost.toFixed(2)}`} />
            <Figure name="市值" value={row.value == null ? "—" : money(row.value)} below={row.weight_pct == null ? "—" : `占 ${row.weight_pct.toFixed(1)}%`} />
            <Figure name="賺賠" value={row.profit == null ? "—" : `${row.profit > 0 ? "+" : row.profit < 0 ? "−" : ""}${money(Math.abs(row.profit))}`} below={percent(row.return_pct)} tone={changeColor(row.return_pct)} className="text-right" />
          </dl>
        </li>
      ))}
    </ul>
  )
}

function Status({ row }: { row: PaperHolding }) {
  const stop = row.stop_distance_pct
  const lines: [string, boolean][] = row.frozen ? [["暫停買賣，等人工確認", true]] : [
    ...(stop == null ? [] : [[stop <= 0 ? "已跌破停損價" : `再跌 ${stop.toFixed(1)}% 自動停損`, stop <= 0] as [string, boolean]]),
    ...(row.sellable === 0 ? [["今天買的，下個交易日才能賣", false] as [string, boolean]] : []),
  ]
  return lines.map(([text, warn]) => <p key={text} className={cn("text-[0.8125rem]", warn ? "text-amber-300" : "text-zinc-400")}>{text}</p>)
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
          : `${EVENTS[event.kind].label} ${event.name}${event.shares ? ` ${sharesText(event.shares)}` : ""}`
        return (
          <li key={index} className="relative flex gap-3 pb-4 last:pb-0">
            {index < events.length - 1 && <span aria-hidden="true" className="absolute left-[0.8125rem] top-8 h-[calc(100%-2rem)] w-px bg-white/8" />}
            <span className={cn("mt-0.5 flex size-[1.625rem] shrink-0 items-center justify-center rounded-full bg-white/6", decision ? event.rejected ? "text-amber-300" : "text-sky-400" : "text-zinc-200")}><Icon size={14} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                <span className="font-medium text-zinc-100">{title}{!decision && event.price != null && <span className="ml-1.5 font-normal tabular-nums text-zinc-300">@ {event.price}</span>}</span>
                <time dateTime={event.at} className="text-[0.8125rem] tabular-nums text-zinc-400">{event.kind === "dividend" ? formatDate(event.at.slice(5, 10)) : formatTimeShort(event.at)}</time>
              </p>
              {decision && event.thesis_holds === false && <p className="mt-0.5 text-[0.8125rem] text-zinc-300">早上的理由不成立了</p>}
              {event.text && (
                <details className="group mt-0.5">
                  <summary title="點一下看完整理由" className={cn("cursor-pointer list-none rounded text-[0.8125rem] leading-relaxed text-zinc-400 hover:text-zinc-200 [&::-webkit-details-marker]:hidden", FOCUS)}>
                    <span className="line-clamp-1 group-open:line-clamp-none">{event.text}</span>
                  </summary>
                </details>
              )}
              {event.kind === "dividend" && <p className="mt-0.5 text-[0.8125rem] tabular-nums text-zinc-400">{money(event.cash)} 元</p>}
              {decision && event.rejected && <p className="mt-0.5 text-[0.8125rem] text-amber-300">{event.rejected}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function Activity({ activity }: { activity: PaperActivity }) {
  const days = (value: number | null) => value == null ? "—" : value === 0 ? "當天買進" : `${value} 天`
  return (
    <>
      <dl className="grid grid-cols-3 gap-x-3 px-4 pb-3 pt-2">
        <Figure name="平均持有" value={days(activity.average_days)} below={activity.average_days == null ? "還沒有賣光過" : "已賣光的股票"} />
        <Figure name="買賣次數" value={`${activity.buys + activity.sells} 次`} below={`買 ${activity.buys}、賣 ${activity.sells}`} />
        <Figure name="每週買賣" value={activity.per_week == null ? "—" : `${activity.per_week} 次`} below={activity.per_week == null ? "滿 5 個交易日才算" : "每 5 個交易日"} />
      </dl>
      <Table>
        <TableHeader>
          <TableRow className="border-white/6 hover:bg-transparent">
            {["股票", "目前持有", "平均持有", "買／賣"].map((name, i) => <TableHead key={name} className={cn("text-[0.8125rem] font-normal text-zinc-400", i ? "text-right" : "pl-4", i === 3 && "pr-4")}>{name}</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody>
          {activity.stocks.map((stock) => (
            <TableRow key={stock.ticker} className="border-white/6 tabular-nums">
              <TableCell className="pl-4"><Link href={`/stock/${stock.ticker}`} className={cn("text-zinc-100 hover:underline", FOCUS)}>{stock.name}<span className="ml-1.5 text-[0.8125rem] text-zinc-400">{stock.ticker}</span></Link></TableCell>
              <TableCell className="text-right">{stock.since ? days(stock.held_days) : <span className="text-zinc-400">已賣光</span>}</TableCell>
              <TableCell className="text-right">{days(stock.average_days)}</TableCell>
              <TableCell className="pr-4 text-right">{stock.buys}／{stock.sells}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </>
  )
}

function Waiting({ orders }: { orders: PaperOrder[] }) {
  return (
    <ul className="divide-y divide-white/6 px-4 pb-2">
      {orders.map((order) => (
        <li key={order.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-3 text-sm">
          <span className="font-medium text-zinc-100">{order.side === "buy" ? "買進" : "賣出"} {order.name}<span className="ml-1.5 text-[0.8125rem] font-normal text-zinc-400">{order.ticker}</span></span>
          <span className="tabular-nums text-zinc-200">{sharesText(order.shares)}{order.filled > 0 && <span className="text-zinc-400">，已成交 {sharesText(order.filled)}</span>}</span>
          <span className="ml-auto tabular-nums text-zinc-200">{order.limit} 元{order.side === "buy" ? "以下買" : "以上賣"}</span>
        </li>
      ))}
    </ul>
  )
}

function Logic({ account, rules }: { account?: PaperAccount; rules: PaperReport["rules"] }) {
  const blocks: [string, ReactNode][] = account ? [
    ["什麼時候買", account.buy_logic], ["什麼時候賣", account.sell_logic],
    ["停損", account.stop_loss == null ? "沒有固定停損，由策略決定" : `跌破平均成本 ${+(account.stop_loss * 100).toFixed(1)}% 自動賣出`],
    ["單股上限", account.max_weight == null ? "不設上限" : `總資產的 ${+(account.max_weight * 100).toFixed(1)}%`],
  ] : []
  return (
    <div className="px-4 pb-5 pt-2 text-sm leading-relaxed">
      {account ? (
        <dl className="grid gap-x-8 gap-y-4 md:grid-cols-2">
          {blocks.map(([name, text]) => <div key={name}><dt className="text-[0.8125rem] text-zinc-400">{name}</dt><dd className="mt-0.5 whitespace-pre-line text-zinc-100">{text}</dd></div>)}
        </dl>
      ) : <p className="text-zinc-300">策略還沒決定。開戶時會寫下買進邏輯、賣出邏輯、停損與單股上限，之後要改就開新帳戶，成績才不會混在一起。</p>}
      <h3 className="mt-5 border-t border-white/7 pt-4 text-[0.8125rem] text-zinc-400">所有帳戶共同的規則</h3>
      <ul className="mt-1.5 list-disc space-y-1 pl-5 text-zinc-300">
        <li>每個帳戶 {money(rules.initial_cents / 100)} 元開始，中途不加錢。</li>
        <li>錢夠買一張就只買整張，不夠才買零股。整張不限檔數，零股最多 {rules.max_odd_tickers} 檔。只買 0050 的帳戶會連零股一起買滿。</li>
        <li>當天買進的股票，當天不能賣。掛單只有當天有效，沒成交就在收盤後取消。</li>
        <li>手續費買賣各 {rules.commission_ppm / 10_000}%，最低 {rules.min_fee_cents / 100} 元；賣出再收證交稅 {rules.tax_ppm / 10_000}%。</li>
      </ul>
    </div>
  )
}

export default async function PaperAccountPage({ params }: { params: Promise<{ id: string }> }) {
  await requireAdmin()
  const { id } = await params
  const report = await fetchFromDataService<PaperReport>("/admin/paper").catch(() => null)
  const item = viewsOf(report?.accounts).find((view) => view.id === id)
  if (report && !item) notFound()
  const account = item?.account
  const waiting = account?.orders.filter((order) => order.status === "pending") ?? []
  const own = item ? curves([item]).filter((line) => line.id === item.id) : [] // 和大盤的比較在首頁，這裡只畫自己

  return (
    <>
      <AdminHeader current="/admin/paper" />
      <AutoRefresh />
      <div className="mx-auto max-w-[80rem] space-y-4 px-4 pb-10 pt-2 md:px-6">
        <Link href="/admin/paper" className={cn("-ml-1 inline-flex h-11 items-center gap-1 rounded-lg pr-2 text-sm text-zinc-400 hover:text-white", FOCUS)}><ChevronLeft size={16} aria-hidden="true" />所有帳戶</Link>
        {!report || !item ? <p role="alert" className="surface px-4 py-4 text-sm text-amber-300">暫時無法取得模擬帳戶，資料服務可能正在重新啟動。</p> : (
          <>
            {account && <EngineAlert message={report.engine_alert} />}
            <Problems views={[item]} />
            <section aria-labelledby="account" className="surface grid gap-x-10 gap-y-5 px-5 py-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] md:px-6">
              <div>
                <h1 id="account" className="flex items-center gap-2.5 text-lg font-semibold text-white">
                  <span className="flex size-8 items-center justify-center rounded-lg" style={{ background: `${item.color}26`, color: item.color }}><item.icon size={17} aria-hidden="true" /></span>{item.label}
                </h1>
                <Balance account={account} initial={account?.initial_cents ?? report.rules.initial_cents} />
                <p className="mt-2.5 text-sm text-zinc-400">{account ? account.as_of ? `收盤資料 ${formatDate(account.as_of)}${account.provisional ? "（暫定）" : ""}` : "等第一次收盤結算" : "還沒開戶"}</p>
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
            {own.length > 0 && <Panel title="總報酬率" note="從第一次買進開始"><PaperChart lines={own} /></Panel>}
            {account && (
              <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
                <div className="space-y-4">
                  <Panel title="目前持股" note={account.holdings.length === 0 ? null : account.priced_at ? "即時價，每分鐘更新" : "用最近一次收盤價計算"} updated={account.priced_at}><Holdings rows={account.holdings} /></Panel>
                  {account.activity.stocks.length > 0 && <Panel title="持有時間與買賣頻率" help="天數是交易日，不含假日。買進到全部賣出算一輪，平均只算已經賣光的。越常買賣，手續費與稅吃掉的報酬越多。"><Activity activity={account.activity} /></Panel>}
                  {waiting.length > 0 && <Panel title="掛單中" note="還沒成交，今天收盤前有效"><Waiting orders={waiting} /></Panel>}
                </div>
                <Panel title="交易紀錄" note="點文字看完整理由"><Timeline events={account.events} /></Panel>
              </div>
            )}
            <details className="surface group">
              <summary className={cn("flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-2xl px-4 py-3 [&::-webkit-details-marker]:hidden", FOCUS)}>
                <h2 className="text-[0.9375rem] font-semibold text-zinc-100">交易邏輯<span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">{item.how}{account && `・版本 ${account.strategy_version}`}</span></h2>
                <ChevronDown size={16} aria-hidden="true" className="ml-auto shrink-0 text-zinc-400 transition-transform group-open:rotate-180" />
              </summary>
              <Logic account={account} rules={report.rules} />
            </details>
          </>
        )}
      </div>
    </>
  )
}
