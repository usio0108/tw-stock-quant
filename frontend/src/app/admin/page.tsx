import type { Metadata } from "next"
import Link from "next/link"
import { Panel } from "@/components/panel"
import { StatCard } from "@/components/stat-card"
import { adminEnabled, isAdmin } from "@/lib/admin-auth"
import { fetchFromDataService } from "@/lib/data-service-client"
import type { AdminStatus, AdminTask } from "@/lib/types"
import { cn, formatDate, formatDateTime } from "@/lib/utils"
import { AdminHeader } from "./admin-header"
import { LoginForm } from "./login-form"

export const metadata: Metadata = { title: "管理｜台股分析" }

// 不用紅綠，免得和漲跌混淆
const STATE: Record<AdminTask["state"], [string, string]> = {
  ok: ["正常", "bg-sky-400/12 text-sky-300"],
  error: ["失敗", "bg-amber-400/15 text-amber-300"],
  stale: ["過期", "bg-amber-400/15 text-amber-300"],
  never: ["沒跑過", "bg-zinc-400/10 text-zinc-300"],
}
const LOG_STATUS = { ok: "成功", empty: "沒有資料", error: "失敗" }

function Tag({ state }: { state: AdminTask["state"] }) {
  return <span className={cn("whitespace-nowrap rounded-md px-1.5 py-0.5 text-[0.8125rem]", STATE[state][1])}>{STATE[state][0]}</span>
}

function dataDate(value: string | null) {
  return value === null ? "—" : value.length === 7 ? value.replace("-", "/") : formatDate(value)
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
  const link = (next: { task?: string; errors?: boolean }) => {
    const values = new URLSearchParams({ ...(next.task && { task: next.task }), ...(next.errors && { errors: "1" }) }).toString()
    return `/admin${values && `?${values}`}#logs`
  }
  const selected = data?.tasks.find((item) => item.id === task)
  const problems = data?.tasks.filter((item) => item.state !== "ok") ?? []

  return (
    <>
      <AdminHeader current="/admin" />
      <div className="mx-auto max-w-[80rem] space-y-4 px-4 py-4 md:px-6">
        <h1 className="flex h-9 items-center text-xl font-semibold text-white">Dashboard</h1>
        {!data ? <p role="alert" className="surface px-4 py-4 text-sm text-amber-300">暫時無法取得狀態，資料服務可能正在重新啟動。</p> : (
          <>
            <div className="grid gap-3 sm:grid-cols-3">
              <StatCard label="同步任務" value={problems.length ? `${problems.length} 項要注意` : "全部正常"}
                hint={problems.length ? problems.map((item) => item.label).join("、") : "每天凌晨 02:00 開始"} />
              <StatCard label="資料庫大小" value={`${(data.database_bytes / 1e9).toFixed(2)} GB`} hint="market.db" />
              <StatCard label="月營收歷史回補" value={data.revenue_history ? `${data.revenue_history.done.toLocaleString()} 檔` : "—"}
                hint={data.revenue_history ? `共 ${data.revenue_history.total.toLocaleString()} 檔，供訊號驗證使用` : undefined} />
            </div>

            <Panel title="同步任務" note="點名稱看紀錄">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-[0.8125rem] text-zinc-400">
                    <tr>{["任務", "狀態", "資料日期", "最近成功"].map((name) => <th key={name} scope="col" className="whitespace-nowrap px-4 py-2 font-normal">{name}</th>)}</tr>
                  </thead>
                  <tbody className="divide-y divide-white/6">
                    {data.tasks.map((item) => (
                      <tr key={item.id}>
                        <th scope="row" className="whitespace-nowrap px-4 text-left font-medium text-zinc-100">
                          {item.has_log ? <Link href={link({ task: item.id })} className="flex min-h-11 items-center hover:text-sky-300">{item.label}</Link>
                            : <span className="flex min-h-11 items-center">{item.label}</span>}
                        </th>
                        <td className="whitespace-nowrap px-4"><Tag state={item.state} />{item.failing > 0 && <span className="ml-2 text-[0.8125rem] text-zinc-400">{item.failing} 頁</span>}</td>
                        <td className="whitespace-nowrap px-4 tabular-nums text-zinc-300">{dataDate(item.data_date)}</td>
                        <td className="whitespace-nowrap px-4 tabular-nums text-zinc-300">{item.finished_at ? formatDateTime(item.finished_at) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel id="logs" title="抓取紀錄" note={`${selected ? `${selected.label}・` : ""}${errorsOnly ? "只看失敗・" : ""}最近 ${data.logs.length} 筆`}>
              <div className="flex flex-wrap gap-2 px-4 py-2">
                <Link href={link({ task, errors: !errorsOnly })} aria-pressed={errorsOnly} role="button"
                  className={cn("flex h-9 items-center rounded-lg border px-3 text-[0.8125rem] max-md:h-11", errorsOnly ? "border-sky-400 text-sky-300" : "border-zinc-700 text-zinc-200 hover:bg-zinc-800")}>
                  只看失敗
                </Link>
                {(task || errorsOnly) && <Link href={link({})} className="flex h-9 items-center px-2 text-[0.8125rem] text-sky-400 hover:underline max-md:h-11">看全部</Link>}
              </div>
              {data.logs.length === 0 ? <p className="px-4 pb-6 pt-2 text-sm text-zinc-400">沒有符合的紀錄。</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full text-[0.8125rem]">
                    <thead className="text-left text-zinc-400">
                      <tr>{["時間", "任務", "結果", "筆數", "內容"].map((name) => <th key={name} scope="col" className="whitespace-nowrap px-4 py-2 font-normal">{name}</th>)}</tr>
                    </thead>
                    <tbody className="divide-y divide-white/6">
                      {data.logs.map((row) => (
                        <tr key={row.id} className="align-top">
                          <td className="whitespace-nowrap px-4 py-2 tabular-nums text-zinc-300">{formatDateTime(row.started_at)}</td>
                          <td className="whitespace-nowrap px-4 py-2 text-zinc-100">{row.label}</td>
                          <td className={cn("whitespace-nowrap px-4 py-2", row.status === "error" ? "text-amber-300" : "text-zinc-300")}>{LOG_STATUS[row.status]}</td>
                          <td className="px-4 py-2 text-right tabular-nums text-zinc-300">{row.row_count?.toLocaleString() ?? "—"}</td>
                          <td className="min-w-64 break-all px-4 py-2 text-zinc-400">{row.error && <span className="block text-amber-300">{row.error}</span>}{row.endpoint}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </>
        )}
      </div>
    </>
  )
}
