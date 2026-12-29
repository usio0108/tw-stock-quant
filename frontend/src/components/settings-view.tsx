"use client"

import { useState, type ChangeEvent } from "react"
import { useRouter } from "next/navigation"
import { Download, Upload } from "lucide-react"
import { Panel } from "@/components/panel"
import { Button } from "@/components/ui/button"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { DEFAULT_SETTINGS, SETTINGS, SETTING_KEYS, saveSetting, type SettingKey, type Settings } from "@/lib/settings"
import { importWatchlist, useWatchlist } from "@/lib/watchlist"

const GROUPS: { title: string; keys: SettingKey[] }[] = [
  { title: "一般", keys: ["home", "text"] },
  { title: "個股分析", keys: ["tab", "interval"] },
]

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

  return (
    <div className="mx-auto max-w-3xl space-y-3 px-4 py-4 md:px-6">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-white">設定</h1>
        <Button variant="outline" size="sm" className="h-11 border-zinc-700" onClick={() => apply(DEFAULT_SETTINGS)}
          disabled={SETTING_KEYS.every((key) => settings[key] === DEFAULT_SETTINGS[key])}>
          全部還原預設
        </Button>
      </div>
      <p className="text-sm text-zinc-400">點選後立即儲存，只套用在這個瀏覽器。</p>
      {saveFailed && <p role="alert" className="text-sm text-amber-300">無法儲存設定，請檢查瀏覽器是否封鎖 cookie。</p>}

      {GROUPS.map(({ title, keys }) => (
        <Panel key={title} title={title}>
          <div className="divide-y divide-zinc-800 px-4">
            {keys.map((key) => (
              <div key={key} className="space-y-2 py-4">
                <p id={`setting-${key}`} className="text-sm font-medium text-zinc-100">{SETTINGS[key].label}</p>
                <ToggleGroup aria-labelledby={`setting-${key}`} aria-describedby={`setting-${key}-help`} value={[settings[key]]}
                  onValueChange={(values) => { if (values.length) apply({ ...settings, [key]: values[0] }) }}
                  className="flex w-full flex-wrap gap-2">
                  {SETTINGS[key].options.map(([value, label]) => (
                    <ToggleGroupItem key={value} value={value}
                      className="h-11 min-w-14 border border-zinc-700 px-4 text-sm text-zinc-300 aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-white">
                      {label}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
                <p id={`setting-${key}-help`} className="text-[0.8125rem] text-zinc-400">{SETTINGS[key].help}</p>
              </div>
            ))}
          </div>
        </Panel>
      ))}

      <WatchlistBackup />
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
    <Panel title="自選股備份" note={`目前 ${tickers.length} 檔`}>
      <div className="flex flex-col gap-3 p-4">
        <p className="text-sm text-zinc-300">自選股只存在這個瀏覽器，清除瀏覽資料就會消失。換電腦或手機時，先下載再到另一台匯入。</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" className="h-11 border-zinc-700 px-4" onClick={download} disabled={!tickers.length}>
            <Download size={16} aria-hidden="true" />下載清單
          </Button>
          <label className="inline-flex h-11 cursor-pointer items-center gap-1.5 rounded-lg border border-zinc-700 px-4 text-sm font-medium hover:bg-zinc-800 has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
            <Upload size={16} aria-hidden="true" />匯入清單
            <input type="file" accept=".txt,.csv,text/plain,text/csv" onChange={upload} className="sr-only" />
          </label>
        </div>
        <p className="text-[0.8125rem] text-zinc-400">匯入只會新增，不會刪掉現有的自選股。文字檔裡每行一個代碼即可。</p>
        <p role="status" className="text-sm text-zinc-100 empty:hidden">{message}</p>
      </div>
    </Panel>
  )
}
