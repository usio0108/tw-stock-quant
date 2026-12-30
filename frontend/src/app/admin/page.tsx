import type { Metadata } from "next"
import Link from "next/link"
import {
  Activity, BadgeCheck, CalendarDays, Check, ChevronDown, CircleDashed, ClockAlert, Compass, Database, FileSpreadsheet,
  Landmark, LineChart, ListChecks, Megaphone, TriangleAlert, Users, Wallet, type LucideIcon,
} from "lucide-react"
import { InfoPopover } from "@/components/info-popover"
import { adminEnabled, isAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { AdminStatus, AdminTask } from "@/lib/types"
import { cn, formatDate, formatDateTime, formatTimeShort } from "@/lib/utils"
import { AdminHeader } from "./admin-header"
import { AutoRefresh } from "./auto-refresh"
import { LoginForm } from "./login-form"

export const metadata: Metadata = { title: "管理｜台股分析" }

// 不用紅綠，免得和漲跌混淆；每種狀態都有圖示和文字，不只靠顏色
const STATE: Record<AdminTask["state"], { label: string; icon: LucideIcon; tone: string }> = {
  ok: { label: "正常", icon: Check, tone: "text-sky-300" },
  error: { label: "失敗", icon: TriangleAlert, tone: "text-amber-300" },
  stale: { label: "過期", icon: ClockAlert, tone: "text-amber-300" },
  never: { label: "還沒跑過", icon: CircleDashed, tone: "text-zinc-400" },
}
const ICONS: Record<string, LucideIcon> = {
  securities: ListChecks, prices: LineChart, announcements: Megaphone, revenue: Wallet, chip: Landmark, holders: Users,
  financials: FileSpreadsheet, fundamental_scan: BadgeCheck, adjusted: CalendarDays, technical_scan: Activity, market_context: Compass,
}
const LOG_STATUS = { ok: "成功", empty: "沒有資料", error: "失敗" }
const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"

function ago(iso: string, now: number) {
  const minutes = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60_000))
  return minutes < 1 ? "剛剛" : minutes < 60 ? `${minutes} 分鐘前` : minutes < 60 * 48 ? `${Math.round(minutes / 60)} 小時前` : `${Math.round(minutes / 1440)} 天前`
}

/** 距離下一次台北 02:00（UTC 18:00）還有多久 */
function untilNightly(now: number) {
  const minutes = Math.ceil((((18 * 3600_000 - now) % 86_400_000) + 86_400_000) % 86_400_000 / 60_000)
  return minutes < 60 ? `${minutes} 分鐘後` : `${Math.round(minutes / 60)} 小時後`
}

function dataDate(value: string | null) {
  return value === null ? "—" : value.length === 7 ? `${Number(value.slice(5))} 月` : formatDate(value).slice(5)
}

function DayStrip({ task }: { task: AdminTask }) {
  const failed = task.days.filter((day) => day.failed > 0).length
  return (
    <InfoPopover label={`${task.label}最近 14 天：${failed ? `${failed} 天有失敗` : "沒有失敗"}`} className="relative z-10 block w-full cursor-help py-1"
      trigger={(
        <span aria-hidden="true" className="flex h-4 items-stretch gap-[3px]">
          {task.days.map((day) => (
            <span key={day.date} className={cn("flex-1 rounded-full", day.failed ? "bg-amber-400" : day.pages ? "bg-sky-500/75" : "bg-zinc-700/60")} />
          ))}
        </span>
      )}>
      <span className="mb-1 block font-medium text-zinc-100">最近 14 天</span>
      {[...task.days].reverse().filter((day) => day.pages > 0).map((day) => (
        <span key={day.date} className="flex justify-between gap-6 tabular-nums">
          <span className="text-zinc-400">{formatDate(day.date).slice(5)}</span>
          <span className={day.failed ? "text-amber-300" : undefined}>{day.failed ? `${day.pages} 頁，${day.failed} 頁失敗` : `${day.pages} 頁成功`}</span>
        </span>
      ))}
      {task.days.every((day) => day.pages === 0) && <span className="text-zinc-400">沒有紀錄</span>}
    </InfoPopover>
  )
}

function TaskCard({ task, now, href, selected }: { task: AdminTask; now: number; href?: string; selected: boolean }) {
  const { label, icon: StateIcon, tone } = STATE[task.state]
  const Icon = ICONS[task.id] ?? Database
  const attention = task.state === "error" || task.state === "stale"
  return (
    <article className={cn("surface relative flex flex-col px-4 py-4", selected && "surface-selected", href && "transition-[filter] hover:brightness-115")}>
      <div className="flex items-center gap-2.5">
        <span className={cn("grid size-9 shrink-0 place-items-center rounded-xl", attention ? "bg-amber-400/12 text-amber-300" : "bg-white/5 text-zinc-300")}>
          <Icon size={17} aria-hidden="true" />
        </span>
        <h3 className="min-w-0 flex-1 text-[0.9375rem] font-medium text-zinc-100">
          {href ? <Link href={href} className={cn("after:absolute after:inset-0 after:rounded-2xl", FOCUS)}>{task.label}</Link> : task.label}
        </h3>
        <span className={cn("flex shrink-0 items-center gap-1 text-[0.8125rem]", tone)}><StateIcon size={14} aria-hidden="true" />{label}</span>
      </div>
      <p className="mt-4 flex items-baseline gap-1.5">
        <span className="text-[1.625rem] font-semibold leading-8 tracking-[-0.025em] tabular-nums text-white">{dataDate(task.data_date)}</span>
        {task.data_date && <span className="text-[0.8125rem] text-zinc-400">的資料</span>}
      </p>
      <p className="mt-0.5 text-[0.8125rem] text-zinc-400">
        {task.finished_at ? `${ago(task.finished_at, now)}更新` : "等下一次同步"}
        {task.failing > 0 && <span className="text-amber-300">，{task.failing} 頁還沒抓到</span>}
      </p>
      {task.days.length > 0 && <div className="mt-auto pt-3"><DayStrip task={task} /></div>}
    </article>
  )
}

type Log = AdminStatus["logs"][number]

/** 同一個任務連續抓的多頁併成一組，間隔超過 10 分鐘就算另一次 */
function groupLogs(logs: Log[]): Log[][] {
  const groups: Log[][] = []
  for (const log of logs) {
    const last = groups.at(-1)
    const near = last && new Date(last.at(-1)!.started_at).getTime() - new Date(log.started_at).getTime() < 600_000
    if (last && near && last[0].label === log.label) last.push(log)
    else groups.push([log])
  }
  return groups
}

/** 網址太長，只留網站和最後一段；日期另外顯示 */
function shortEndpoint(endpoint: string) {
  if (!endpoint.startsWith("http")) return endpoint
  const url = new URL(endpoint)
  const date = url.searchParams.get("date")?.replaceAll("/", "")
  const day = date?.length === 8 ? `・${date.slice(4, 6)}/${date.slice(6)} 的資料` : ""
  return `${url.hostname.replace(/^www\./, "")}・${url.pathname.split("/").pop()}${day}`
}

function LogGroup({ logs }: { logs: Log[] }) {
  const failed = logs.filter((log) => log.status === "error").length
  const rows = logs.reduce((sum, log) => sum + (log.row_count ?? 0), 0)
  return (
    <li className="relative pl-9">
      <span aria-hidden="true" className="absolute inset-y-0 left-[1.1875rem] w-px bg-white/8" />
      <span aria-hidden="true" className={cn("absolute left-4 top-[1.125rem] size-[0.4375rem] rounded-full ring-4 ring-[oklch(0.21_0.006_262)]", failed ? "bg-amber-400" : "bg-sky-400")} />
      <details open={failed > 0} className="group">
        <summary className={cn("flex min-h-11 cursor-pointer list-none flex-wrap items-center gap-x-3 rounded-lg px-2 py-1.5 text-sm hover:bg-white/3 [&::-webkit-details-marker]:hidden", FOCUS)}>
          <span className="font-medium text-zinc-100">{logs[0].label}</span>
          <span className={failed ? "text-amber-300" : "text-zinc-400"}>
            {failed ? `${logs.length} 頁，${failed} 頁失敗` : rows > 0 ? `${logs.length} 頁，共 ${rows.toLocaleString()} 筆` : `${logs.length} 頁，沒有新資料`}
          </span>
          <span className="ml-auto flex items-center gap-2 text-[0.8125rem] tabular-nums text-zinc-400">
            {formatTimeShort(logs[0].started_at)}
            <ChevronDown size={14} aria-hidden="true" className="transition-transform group-open:rotate-180" />
          </span>
        </summary>
        <ul className="mb-2 ml-2 space-y-1.5 border-l border-white/6 pl-3 text-[0.8125rem]">
          {logs.map((log) => (
            <li key={log.id}>
              <div className="flex flex-wrap gap-x-3">
                <span className="min-w-0 break-all text-zinc-300" title={log.endpoint}>{shortEndpoint(log.endpoint)}</span>
                <span className={cn("ml-auto whitespace-nowrap tabular-nums", log.status === "error" ? "text-amber-300" : "text-zinc-400")}>
                  {log.status === "ok" ? `${log.row_count?.toLocaleString() ?? 0} 筆` : LOG_STATUS[log.status]}
                </span>
              </div>
              {log.error && <p className="mt-0.5 break-all text-amber-300">{log.error}</p>}
            </li>
          ))}
        </ul>
      </details>
    </li>
  )
}

function Overview({ data, now }: { data: AdminStatus; now: number }) {
  const problems = data.tasks.filter((task) => task.state === "error" || task.state === "stale")
  const waiting = data.tasks.filter((task) => task.state === "never").length
  const latest = data.tasks.map((task) => task.finished_at).filter((at) => at !== null).sort((a, b) => new Date(a).getTime() - new Date(b).getTime()).at(-1)
  const Icon = problems.length ? TriangleAlert : waiting ? CircleDashed : Check
  return (
    <section aria-labelledby="overview" className="surface flex flex-wrap items-center gap-x-5 gap-y-4 px-5 py-6 md:px-7">
      <span className={cn("grid size-14 shrink-0 place-items-center rounded-full ring-1", problems.length ? "bg-amber-400/12 text-amber-300 ring-amber-400/30" : "bg-sky-400/12 text-sky-300 ring-sky-400/30")}>
        <Icon size={26} aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1">
        <h2 id="overview" className="text-[1.625rem] font-semibold leading-9 tracking-[-0.025em] text-white">
          {problems.length ? `${problems.length} 個任務要注意` : waiting ? `${waiting} 個任務還沒跑過` : "一切正常"}
        </h2>
        <p className="mt-0.5 text-sm text-zinc-400">
          {problems.length ? problems.map((task) => task.label).join("、") : latest ? `最近更新 ${ago(latest, now)}` : "還沒有同步過"}
        </p>
      </div>
      <dl className="flex gap-8 max-md:w-full">
        {[["正常", `${data.tasks.filter((task) => task.state === "ok").length} / ${data.tasks.length}`], ["下次更新", untilNightly(now)], ["資料庫", `${(data.database_bytes / 1e9).toFixed(2)} GB`]].map(([name, value]) => (
          <div key={name}>
            <dt className="text-[0.8125rem] text-zinc-400">{name}</dt>
            <dd className="mt-0.5 whitespace-nowrap text-lg font-semibold tabular-nums text-white">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Backfill({ backfill, now, href }: { backfill: NonNullable<AdminStatus["backfill"]>; now: number; href: string }) {
  const { done, total, per_hour } = backfill
  if (done === 0 || done >= total) return null
  const percent = Math.floor((done / total) * 100)
  const finish = per_hour ? new Date(now + ((total - done) / per_hour) * 3600_000).toISOString() : null
  return (
    <section aria-labelledby="backfill" className="surface px-5 py-4 md:px-7">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id="backfill" className="text-[0.9375rem] font-medium text-zinc-100">月營收歷史回補</h2>
        <p className="text-[0.8125rem] text-zinc-400">{finish ? `預計 ${formatTimeShort(finish)} 補完` : "目前沒有在跑"}</p>
        <Link href={href} className={cn("text-[0.8125rem] text-sky-400 hover:underline", FOCUS)}>看紀錄</Link>
        <p className="ml-auto text-lg font-semibold tabular-nums text-white">{percent}%<span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">{done.toLocaleString()} / {total.toLocaleString()} 檔</span></p>
      </div>
      <div role="progressbar" aria-labelledby="backfill" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="mt-3 h-2 overflow-hidden rounded-full bg-sky-400/12">
        <div className="h-full rounded-full bg-sky-400" style={{ width: `${(done / total) * 100}%` }} />
      </div>
    </section>
  )
}

export default async function AdminPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  if (!(await isAdmin())) {
    return (
      <div className="mx-auto max-w-sm px-4 py-16">
        <div className="surface px-5 py-6">
          <h1 className="text-xl font-semibold text-white">管理</h1>
          {adminEnabled() ? <LoginForm /> : (
            <p className="mt-2 text-sm leading-relaxed text-zinc-300">還沒有設定密碼。在 server 的 .env 加上 ADMIN_PASSWORD，再重新部署。</p>
          )}
        </div>
      </div>
    )
  }

  const params = await searchParams
  const task = typeof params.task === "string" ? params.task : ""
  const errorsOnly = params.errors === "1"
  const query = new URLSearchParams({ ...(task && { task }), ...(errorsOnly && { errors_only: "true" }) })
  const data = await fetchFromDataService<AdminStatus>(`/admin/status?${query}`).catch(() => null)
  const now = new Date().getTime()
  const link = (next: { task?: string; errors?: boolean }) => {
    const values = new URLSearchParams({ ...(next.task && { task: next.task }), ...(next.errors && { errors: "1" }) }).toString()
    return `/admin${values && `?${values}`}#logs`
  }
  const selected = task === "backfill" ? "月營收歷史回補" : data?.tasks.find((item) => item.id === task)?.label
  const groups = [["每日抓取", "點卡片看紀錄，長條是最近 14 天", data?.tasks.filter((item) => item.days.length > 0)],
    ["計算結果", "抓完資料後自動計算", data?.tasks.filter((item) => item.days.length === 0)]] as const

  return (
    <>
      <AdminHeader current="/admin" />
      <AutoRefresh />
      <div className="mx-auto max-w-[80rem] space-y-8 px-4 pb-10 pt-4 md:px-6">
        <h1 className="sr-only">Dashboard</h1>
        {!data ? <p role="alert" className="surface px-4 py-4 text-sm text-amber-300">暫時無法取得狀態，資料服務可能正在重新啟動。</p> : (
          <>
            <div className="space-y-3">
              <Overview data={data} now={now} />
              {data.backfill && <Backfill backfill={data.backfill} now={now} href={link({ task: "backfill" })} />}
            </div>

            {groups.map(([title, note, tasks]) => (
              <section key={title} aria-label={title}>
                <h2 className="mb-3 px-1 text-[0.9375rem] font-semibold text-zinc-100">{title}<span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">{note}</span></h2>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                  {tasks?.map((item) => (
                    <TaskCard key={item.id} task={item} now={now} selected={item.id === task} href={item.days.length > 0 ? link({ task: item.id, errors: errorsOnly }) : undefined} />
                  ))}
                </div>
              </section>
            ))}

            <section id="logs" aria-labelledby="logs-title" className="scroll-mt-4">
              <div className="mb-3 flex flex-wrap items-center gap-2 px-1">
                <h2 id="logs-title" className="mr-auto text-[0.9375rem] font-semibold text-zinc-100">
                  {selected ? `${selected}的紀錄` : "最近紀錄"}<span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">最近 {data.logs.length} 筆</span>
                </h2>
                {selected && <Link href={link({ errors: errorsOnly })} className={cn("flex h-9 items-center px-2 text-[0.8125rem] text-sky-400 hover:underline max-md:h-11", FOCUS)}>看全部任務</Link>}
                <div role="group" aria-label="篩選紀錄" className="flex rounded-xl bg-zinc-900 p-1 ring-1 ring-white/7">
                  {([["全部", false], ["只看失敗", true]] as const).map(([name, value]) => (
                    <Link key={name} href={link({ task, errors: value })} aria-current={errorsOnly === value ? "true" : undefined}
                      className={cn("flex h-8 items-center rounded-lg px-3 text-[0.8125rem] max-md:h-10", FOCUS, errorsOnly === value ? "bg-zinc-700 text-white" : "text-zinc-400 hover:text-white")}>
                      {name}
                    </Link>
                  ))}
                </div>
              </div>
              <div className="surface px-2 py-3">
                {data.logs.length === 0
                  ? <p className="px-3 py-6 text-center text-sm text-zinc-400">{errorsOnly ? "沒有失敗的紀錄" : "還沒有紀錄"}</p>
                  : <ol>{groupLogs(data.logs).map((logs) => <LogGroup key={logs[0].id} logs={logs} />)}</ol>}
              </div>
            </section>
            <p className="px-1 text-[0.8125rem] text-zinc-400">每分鐘自動更新，畫面時間 {formatDateTime(new Date(now).toISOString())}</p>
          </>
        )}
      </div>
    </>
  )
}
