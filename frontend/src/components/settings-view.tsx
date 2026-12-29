"use client"

import { useState, type ChangeEvent, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import { ChevronDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import { DEFAULT_SETTINGS, SETTINGS, SETTING_KEYS, saveSetting, type SettingKey, type Settings } from "@/lib/settings"
import { importWatchlist, useWatchlist } from "@/lib/watchlist"

const BUTTON = "h-9 border-zinc-700 px-3.5 max-md:h-11"

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 px-1 text-[0.8125rem] font-medium text-zinc-400">{title}</h2>
      <div className="surface divide-y divide-white/6">{children}</div>
    </section>
  )
}

/** 左邊名稱與說明，右邊控制項 */
function SettingRow({ label, labelFor, help, children }: { label: string; labelFor?: string; help: string; children: ReactNode }) {
  const Label = labelFor ? "label" : "p"
  return (
    <div className="flex min-h-16 items-center justify-between gap-4 px-4 py-3">
      <div className="min-w-0">
        <Label htmlFor={labelFor} className="text-sm font-medium text-zinc-100">{label}</Label>
        <p id={labelFor && `${labelFor}-help`} className="mt-0.5 text-pretty text-[0.8125rem] leading-normal text-zinc-400">{help}</p>
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  )
}

export function SettingsView({ initial }: { initial: Settings }) {
  const router = useRouter()
  const [settings, setSettings] = useState(initial)
  const [saveFailed, setSaveFailed] = useState(false)

  function apply(next: Settings) {
    const changed = SETTING_KEYS.filter((key) => next[key] !== settings[key])
    if (!changed.map((key) => saveSetting(key, next[key])).every(Boolean)) return setSaveFailed(true)
    setSaveFailed(false)
    setSettings(next)
    router.refresh() // 文字大小由最外層版面套用
  }

  const select = (key: SettingKey) => (
    <SettingRow label={SETTINGS[key].label} labelFor={`setting-${key}`} help={SETTINGS[key].help}>
      <span className="relative block">
        <select id={`setting-${key}`} aria-describedby={`setting-${key}-help`} value={settings[key]}
          onChange={(event) => apply({ ...settings, [key]: event.target.value })}
          className="h-9 w-32 cursor-pointer appearance-none rounded-lg border border-zinc-700 bg-zinc-800 pl-3 pr-8 text-sm text-zinc-100 outline-none hover:border-zinc-600 focus-visible:ring-3 focus-visible:ring-ring/50 max-md:h-11">
          {SETTINGS[key].options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-400" />
      </span>
    </SettingRow>
  )

  return (
    <div className="mx-auto max-w-2xl space-y-7 px-4 py-6 md:px-6 md:py-10">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">設定</h1>
        <p className="mt-1 text-sm text-zinc-400">變更會自動儲存，只套用在這個瀏覽器。</p>
        {saveFailed && <p role="alert" className="mt-2 text-sm text-amber-300">無法儲存設定，請檢查瀏覽器是否封鎖 cookie。</p>}
      </div>
      <Group title="一般">{select("home")}{select("text")}</Group>
      <Group title="個股分析">{select("tab")}{select("interval")}</Group>
      <WatchlistBackup />
      <Group title="重設">
        <SettingRow label="還原預設值" help="上面的選項全部恢復原狀，不影響自選股。">
          <Button variant="outline" className={BUTTON} onClick={() => apply(DEFAULT_SETTINGS)}
            disabled={SETTING_KEYS.every((key) => settings[key] === DEFAULT_SETTINGS[key])}>還原</Button>
        </SettingRow>
      </Group>
    </div>
  )
}

function WatchlistBackup() {
  const tickers = useWatchlist()
  const [message, setMessage] = useState<string | null>(null)

  function download() {
    const url = URL.createObjectURL(new Blob([tickers.join("\n")], { type: "text/plain" }))
    Object.assign(document.createElement("a"), { href: url, download: "watchlist.txt" }).click()
    URL.revokeObjectURL(url)
  }

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const file = input.files?.[0]
    if (!file) return
    const result = importWatchlist(await file.text().catch(() => ""))
    input.value = "" // 同一個檔案可以再選一次
    setMessage(!result ? "無法儲存自選股，請檢查瀏覽器儲存空間或權限。"
      : !result.found ? "檔案裡找不到股票代碼，自選股沒有變動。"
      : `找到 ${result.found} 檔，新增 ${result.added} 檔${result.added < result.found ? "，其餘原本就在清單裡" : ""}。`)
  }

  return (
    <div>
      <Group title="自選股備份">
        <SettingRow label="下載清單" help={`目前 ${tickers.length} 檔。清除瀏覽資料會讓自選股消失，建議偶爾備份。`}>
          <Button variant="outline" className={BUTTON} onClick={download} disabled={!tickers.length}>下載</Button>
        </SettingRow>
        <SettingRow label="匯入清單" help="每行一個代碼的文字檔。只會新增，不會刪掉現有的。">
          <label className={`inline-flex cursor-pointer items-center rounded-lg border bg-input/30 text-sm font-medium hover:bg-input/50 has-focus-visible:ring-3 has-focus-visible:ring-ring/50 ${BUTTON}`}>
            匯入<span className="sr-only">自選股清單</span>
            <input type="file" accept=".txt,.csv,text/plain,text/csv" onChange={upload} className="sr-only" />
          </label>
        </SettingRow>
      </Group>
      <p role="status" className="mt-2 px-1 text-sm text-zinc-200 empty:hidden">{message}</p>
    </div>
  )
}
