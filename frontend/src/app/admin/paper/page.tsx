import type { Metadata } from "next"
import type { ReactNode } from "react"
import Link from "next/link"
import { ArrowDownRight, ArrowUpRight, Ban, CircleDashed, Coins, Eye, FlaskConical, ListChecks, NotebookPen, Sunrise, TriangleAlert, Wrench, type LucideIcon } from "lucide-react"
import { Term } from "@/components/info-popover"
import { Panel } from "@/components/panel"
import { requireAdmin } from "@/lib/admin-auth"
import { NEUTRAL } from "@/lib/chart-colors"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { MarketContext, MarketIndicesData, PaperAccount, PaperEvent, PaperHolding, PaperKind, PaperReport } from "@/lib/types"
import { changeColor, changeTone, cn, formatDate, formatTimeShort } from "@/lib/utils"
import { AdminHeader } from "../admin-header"
import { AutoRefresh } from "../auto-refresh"
import { PaperChart, type PaperLine } from "./paper-chart"

export const metadata: Metadata = { title: "模擬交易｜台股分析" }

const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
const TRIAL_DAYS = 20 // 前 20 個交易日只檢查系統，不判斷好壞

// 帳戶顏色避開紅綠（漲跌專用）；三色通過色盲檢查，圖上另有圖例與數字
const ACCOUNTS: { kind: Exclude<PaperKind, "benchmark">; label: string; how: string; question: string; color: string; icon: LucideIcon }[] = [
  { kind: "intraday", label: "盤中觀察", how: "AI 開盤前決定，盤中再看走勢調整", question: "看今日走勢有沒有幫助？", color: "#3987e5", icon: Eye },
  { kind: "preopen", label: "只看開盤前", how: "同一個 AI，開盤後就不再改", question: "拿來和盤中觀察比較", color: "#c98500", icon: Sunrise },
  { kind: "rule", label: "照規則買", how: "照選股規則買，不經過 AI", question: "AI 有沒有比規則好？", color: "#d55181", icon: ListChecks },
]

const signed = (value: number, digits = 2) => `${value > 0 ? "+" : ""}${value.toFixed(digits)}`
const percent = (value: number | null | undefined, digits = 2) => value == null ? "—" : `${signed(value, digits)}%`
const money = (value: number) => Math.round(value).toLocaleString("en-US")

function Stat({ name, help, children }: { name: string; help?: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-[0.8125rem] text-zinc-400">{help ? <Term help={help}>{name}</Term> : name}</dt>
      <dd className="text-sm tabular-nums text-zinc-100">{children}</dd>
    </div>
  )
}

function Verdict({ accounts, started }: { accounts: Map<PaperKind, PaperAccount>; started: boolean }) {
  const main = accounts.get("intraday") ?? accounts.get("preopen") ?? accounts.get("rule")
  if (!started || main?.return_pct == null) {
    return (
      <section aria-labelledby="verdict" className="surface px-5 py-5 md:px-6">
        <h2 id="verdict" className="flex items-center gap-2.5 text-xl font-semibold text-white">
          <CircleDashed size={20} aria-hidden="true" className="text-sky-400" />{accounts.size ? "等第一次收盤結算" : "還沒開始交易"}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-zinc-300">
          {accounts.size ? "帳戶已經開立，隔天凌晨會算出第一筆報酬率。" : "三個帳戶會用同一天、同樣的資金開始，再和 0050 比報酬率。開始後，成績會出現在這裡。"}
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

function AccountCard({ item, account, benchmark, initial, selected }: {
  item: (typeof ACCOUNTS)[number]; account?: PaperAccount; benchmark?: PaperAccount; initial: number; selected: boolean
}) {
  const Icon = item.icon
  const settled = account?.return_pct != null
  const gap = settled && benchmark?.return_pct != null ? account.return_pct! - benchmark.return_pct : null
  return (
    <article className={cn("surface relative flex flex-col px-5 pb-5 pt-4", account && "transition-shadow hover:brightness-110", selected && "surface-selected")}>
      <div className="flex items-center gap-2.5">
        <span className="flex size-8 items-center justify-center rounded-lg" style={{ background: `${item.color}26`, color: item.color }}><Icon size={17} aria-hidden="true" /></span>
        <h3 className="font-medium text-zinc-100">
          {account ? <Link href={`/admin/paper?account=${item.kind}#detail`} scroll={false} aria-current={selected ? "true" : undefined} className={cn("after:absolute after:inset-0 after:rounded-2xl", FOCUS)}>{item.label}</Link> : item.label}
        </h3>
        {!account && <span className="ml-auto rounded-full bg-zinc-400/10 px-2.5 py-0.5 text-[0.8125rem] text-zinc-300">還沒開戶</span>}
        {settled && <span className={cn("ml-auto rounded-full px-2.5 py-0.5 text-[0.8125rem] tabular-nums", changeTone(account.day_change_pct))}>當日 {percent(account.day_change_pct)}</span>}
      </div>
      <p className="mt-2 text-[0.8125rem] text-zinc-400">{item.how}</p>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-2.5">
        <span className={cn("text-[2.25rem] font-semibold leading-none tracking-[-0.03em] tabular-nums", settled ? changeColor(account.return_pct) : "text-zinc-100")}>
          {settled ? percent(account.return_pct) : money(initial / 100)}
        </span>
        <span className="text-[0.8125rem] text-zinc-400">{settled ? `${money(account.equity_cents! / 100)} 元` : "元起始資金"}</span>
      </p>
      {settled ? (
        <dl className="relative mt-5 space-y-2 border-t border-white/7 pt-4">
          <Stat name="和 0050 差距" help="報酬率減掉 0050 的報酬率，單位是百分點。正數代表贏過大盤。"><span className={changeColor(gap)}>{gap == null ? "—" : signed(gap)}</span></Stat>
          <Stat name="最大跌幅" help="從最高點算起，最多跌掉多少。越接近 0 越穩。">{percent(account.max_drawdown_pct)}</Stat>
          <Stat name="現金比例">{account.cash_pct!.toFixed(0)}%</Stat>
        </dl>
      ) : (
        <p className="mt-5 border-t border-white/7 pt-4 text-sm text-zinc-300">{item.question}</p>
      )}
    </article>
  )
}

function Problems({ accounts }: { accounts: PaperAccount[] }) {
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

const CELL = "whitespace-nowrap px-3 py-3 text-right tabular-nums"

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
      <table className="hidden w-full text-sm md:table">
        <thead className="text-[0.8125rem] text-zinc-400">
          <tr className="border-b border-white/7">
            <th scope="col" className="px-4 py-2 text-left font-normal">股票</th>
            {["股數", "平均成本", "收盤價", "報酬率", "占比"].map((name) => <th key={name} scope="col" className="px-3 py-2 text-right font-normal">{name}</th>)}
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
      </table>
    </>
  )
}

function StopText({ row }: { row: PaperHolding }) {
  if (row.frozen) return <span className="text-amber-300">暫停買賣</span>
  const wait = row.sellable === 0 ? "今天不能賣・" : ""
  if (row.stop_distance_pct == null) return `${wait}沒有收盤價`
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

function Market({ indices, context, etf }: { indices: MarketIndicesData | null; context: MarketContext | null; etf: PaperLine["points"] }) {
  const quarter = etf.at(-1)?.return_pct
  return (
    <Panel title="現在的市場">
      <ul className="divide-y divide-white/6 px-4 pb-2">
        {([["加權指數", indices?.taiex], ["櫃買指數", indices?.otc]] as const).map(([name, quote]) => (
          <li key={name} className="flex items-center justify-between gap-3 py-3">
            <span className="text-sm text-zinc-300">{name}</span>
            <span className="text-right">
              <span className="block text-lg font-semibold tabular-nums text-white">{quote ? quote.value.toLocaleString("en-US", { maximumFractionDigits: 2 }) : "—"}</span>
              <span className={cn("block text-[0.8125rem] tabular-nums", changeColor(quote?.change_pct))}>{percent(quote?.change_pct)}</span>
            </span>
          </li>
        ))}
        <li className="flex items-center justify-between gap-3 py-3">
          <Term help="比較對象。含股利的還原價，從三個月前的收盤算起。" className="text-sm text-zinc-300">0050 近三個月</Term>
          <span className={cn("text-lg font-semibold tabular-nums", changeColor(quarter))}>{percent(quarter)}</span>
        </li>
        <li className="flex items-center justify-between gap-3 py-3">
          <Term help="用季線與四項風險判斷，只是提醒，不是漲跌預測。" className="text-sm text-zinc-300">市場環境</Term>
          <span className="text-lg font-semibold text-white">{context?.state ?? "—"}</span>
        </li>
      </ul>
    </Panel>
  )
}

function Rules({ rules }: { rules: PaperReport["rules"] }) {
  const items = [
    ["每個帳戶", `${money(rules.initial_cents / 100)} 元`, "中途不加錢，只比報酬率"],
    ["單股上限", `${rules.max_weight * 100}%`, `一檔最多買 ${money(rules.initial_cents * rules.max_weight / 100)} 元`],
    ["停損", `−${Math.round(rules.stop_loss * 100)}%`, "跌破平均成本就賣出"],
    ["盤中新買", `${rules.max_intraday_buys} 檔`, "每天上限，避免頻繁交易"],
    ["手續費", `${rules.commission_ppm / 10_000}%`, `買賣都收，最低 ${rules.min_fee_cents / 100} 元`],
    ["證交稅", `${rules.tax_ppm / 10_000}%`, "賣出時收"],
  ]
  return (
    <Panel title="交易規則" note="由系統強制執行，AI 不能繞過">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-5 px-4 pb-5 pt-3 md:grid-cols-3 xl:grid-cols-6">
        {items.map(([name, value, note]) => (
          <div key={name}>
            <dt className="text-[0.8125rem] text-zinc-400">{name}</dt>
            <dd><span className="mt-0.5 block text-lg font-semibold tabular-nums text-white">{value}</span><span className="block text-[0.8125rem] leading-relaxed text-zinc-400">{note}</span></dd>
          </div>
        ))}
      </dl>
      <p className="border-t border-white/7 px-4 py-3 text-[0.8125rem] text-zinc-400">錢夠買一張就只買整張，不夠才買零股。當天買進的股票，當天不能賣。</p>
    </Panel>
  )
}

export default async function PaperPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  await requireAdmin()
  const quiet = <T,>(path: string) => fetchFromDataService<T>(path).catch(() => null)
  const [report, indices, context, candles, params] = await Promise.all([
    quiet<PaperReport>("/admin/paper"), quiet<MarketIndicesData>("/market/indices"), quiet<MarketContext>("/market/context"),
    quiet<{ candles?: { time: string; close: number }[] }>("/stocks/0050/candles?period=3mo&interval=1d"), searchParams,
  ])
  const accounts = new Map(report?.accounts.map((account) => [account.kind, account]))
  const closes = candles?.candles ?? []
  const etf = closes.map((bar) => ({ date: bar.time, return_pct: (bar.close / closes[0].close - 1) * 100 }))
  const lines: PaperLine[] = [...ACCOUNTS, { kind: "benchmark" as const, label: "0050", color: NEUTRAL }].flatMap(({ kind, label, color }) => {
    const curve = accounts.get(kind)?.curve
    return curve?.length ? [{ id: kind, label, color, dashed: kind === "benchmark", points: curve }] : []
  })
  const started = lines.length > 0
  const selected = ACCOUNTS.find((item) => item.kind === params.account && accounts.has(item.kind)) ?? ACCOUNTS.find((item) => accounts.has(item.kind))
  const detail = selected && accounts.get(selected.kind)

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
            <Verdict accounts={accounts} started={started} />
            <section aria-label="三個帳戶" className="grid gap-4 md:grid-cols-3">
              {ACCOUNTS.map((item) => (
                <AccountCard key={item.kind} item={item} account={accounts.get(item.kind)} benchmark={accounts.get("benchmark")}
                  initial={accounts.get(item.kind)?.initial_cents ?? report.rules.initial_cents} selected={started && item.kind === selected?.kind} />
              ))}
            </section>
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
              <Panel title={started ? "報酬率比較" : "比較對象 0050 的近三個月走勢"} note={started ? "每天收盤後更新" : "帳戶開始後，會改成一起比較"}>
                {started ? <PaperChart lines={lines} />
                  : etf.length > 1 ? <PaperChart lines={[{ id: "etf", label: "0050", color: NEUTRAL, points: etf }]} />
                    : <p className="px-4 pb-5 pt-3 text-sm text-zinc-400">暫時取不到 0050 走勢。</p>}
              </Panel>
              <Market indices={indices} context={context} etf={etf} />
            </div>
            {detail && (
              <div id="detail" className="grid scroll-mt-4 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
                <Panel title={`${selected.label}的持股`} note={`交易 ${detail.trades} 筆・費用占 ${detail.cost_pct.toFixed(2)}%`}><Holdings rows={detail.holdings} /></Panel>
                <Panel title="決策與交易" note={selected.label}><Timeline events={detail.events} /></Panel>
              </div>
            )}
            <Rules rules={report.rules} />
          </>
        )}
      </div>
    </>
  )
}
