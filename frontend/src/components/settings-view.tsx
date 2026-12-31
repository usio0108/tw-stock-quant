"use client"

import { useState, type ChangeEvent, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import { Select } from "@/components/select"
import { AiConnection, CliSetup, ExternalSetup, type AiStatus } from "@/components/ai-settings"
import { Button } from "@/components/ui/button"
import { ArrowDown, ArrowUp } from "lucide-react"
import type { ProviderId } from "@/lib/ai-providers"
import type { SettingsTab } from "@/lib/settings-dialog"
import { DEFAULT_SETTINGS, HOME_CARDS, SETTINGS, SETTING_KEYS, formatCards, parseCards, saveSetting, type CardChoice, type SettingKey, type Settings } from "@/lib/settings"
import { importWatchlist, useWatchlist } from "@/lib/watchlist"

const BUTTON = "h-9 border-zinc-700 px-3.5 max-md:h-11"

function Group({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section>
      {title && <h3 className="mb-2 px-1 text-[0.8125rem] font-medium text-zinc-400">{title}</h3>}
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

const DEFAULT_CARDS = formatCards(parseCards())

export function SettingsView({ tab, initial, initialCards, ai }: {
  tab: SettingsTab; initial: Settings; initialCards: CardChoice[]; ai: Record<ProviderId, AiStatus>
}) {
  const router = useRouter()
  const [settings, setSettings] = useState(initial)
  const [cards, setCards] = useState(initialCards)
  const [saveFailed, setSaveFailed] = useState(false)

  function apply(next: Settings) {
    const changed = SETTING_KEYS.filter((key) => next[key] !== settings[key])
    if (!changed.map((key) => saveSetting(key, next[key])).every(Boolean)) return setSaveFailed(true)
    setSaveFailed(false)
    setSettings(next)
    router.refresh() // 文字大小由最外層版面套用
  }

  function applyCards(next: CardChoice[]) {
    const saved = saveSetting("cards", formatCards(next))
    setSaveFailed(!saved)
    if (saved) setCards(next)
    return saved
  }

  const select = (key: SettingKey) => (
    <SettingRow label={SETTINGS[key].label} labelFor={`setting-${key}`} help={SETTINGS[key].help}>
      <Select id={`setting-${key}`} aria-describedby={`setting-${key}-help`} value={settings[key]} className={key === "provider" || key === "ai" ? "w-44 max-md:w-36" : "w-32"}
        onChange={(event) => apply({ ...settings, [key]: event.target.value })}>
        {SETTINGS[key].options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </Select>
    </SettingRow>
  )

  return (
    <div className="space-y-7">
      {saveFailed && <p role="alert" className="text-sm text-amber-300">無法儲存設定，請檢查瀏覽器是否封鎖 cookie。</p>}
      {tab === "general" && <>
        <Group>{select("home")}{select("text")}</Group>
        <Group title="重設">
          <SettingRow label="還原預設值" help="所有選項恢復原狀，不影響自選股。">
            <Button variant="outline" className={BUTTON} onClick={() => { if (applyCards(parseCards())) apply(DEFAULT_SETTINGS) }}
              disabled={formatCards(cards) === DEFAULT_CARDS && SETTING_KEYS.every((key) => settings[key] === DEFAULT_SETTINGS[key])}>還原</Button>
          </SettingRow>
        </Group>
      </>}
      {tab === "stock" && <>
        <Group title="個股分析">{select("tab")}{select("interval")}</Group>
        <Group title="選股">{select("turnover")}</Group>
        <HomeCards cards={cards} onChange={applyCards} />
      </>}
      {tab === "ai" && <>
        <Group title="在網站裡問 AI">
          {select("ai")}
          {settings.ai === "api" && <>{select("provider")}<AiConnection key={settings.provider} provider={settings.provider} status={ai[settings.provider]} /></>}
          {settings.ai === "cli" && <CliSetup chosen={settings.cli} onChange={(cli) => apply({ ...settings, cli })} />}
        </Group>
        <Group title="在其他 AI 使用"><ExternalSetup /></Group>
      </>}
      {tab === "watchlist" && <WatchlistBackup />}
    </div>
  )
}

function HomeCards({ cards, onChange }: { cards: CardChoice[]; onChange: (cards: CardChoice[]) => void }) {
  function move(from: number, step: number) {
    const next = [...cards]
    next.splice(from + step, 0, ...next.splice(from, 1))
    onChange(next)
  }
  const arrow = "flex size-9 items-center justify-center rounded-lg text-zinc-300 hover:bg-white/8 disabled:text-zinc-600 disabled:hover:bg-transparent max-md:size-11"

  return (
    <Group title="個股分析首頁的卡片">
      {cards.map(({ id, visible }, i) => (
        <div key={id} className="flex min-h-13 items-center gap-1 px-4 py-1.5">
          <span className={`flex-1 text-sm font-medium ${visible ? "text-zinc-100" : "text-zinc-400"}`}>{HOME_CARDS[id]}</span>
          <button type="button" className={arrow} aria-label={`${HOME_CARDS[id]}往前移`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={16} aria-hidden="true" /></button>
          <button type="button" className={arrow} aria-label={`${HOME_CARDS[id]}往後移`} disabled={i === cards.length - 1} onClick={() => move(i, 1)}><ArrowDown size={16} aria-hidden="true" /></button>
          <label className="relative ml-2 flex cursor-pointer items-center py-2.5">
            <span className="sr-only">顯示{HOME_CARDS[id]}</span>
            <input type="checkbox" role="switch" checked={visible} onChange={() => onChange(cards.map((card) => (card.id === id ? { ...card, visible: !visible } : card)))} className="peer sr-only" />
            <span aria-hidden="true" className="h-6 w-10 rounded-full bg-zinc-600 p-0.5 transition-colors after:block after:size-5 after:rounded-full after:bg-white after:transition-transform peer-checked:bg-primary peer-checked:after:translate-x-4 peer-focus-visible:ring-3 peer-focus-visible:ring-ring/50" />
          </label>
        </div>
      ))}
    </Group>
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
      <Group>
        <SettingRow label="下載清單" help={`目前 ${tickers.length} 檔。清除瀏覽資料會讓自選股消失，建議偶爾備份。`}>
          <Button variant="outline" className={BUTTON} onClick={download} disabled={!tickers.length}>下載</Button>
        </SettingRow>
        <SettingRow label="匯入清單" help="每行一個代碼的文字檔。只會新增，不會刪掉現有的。">
          <label className={`relative inline-flex cursor-pointer items-center rounded-lg border bg-input/30 text-sm font-medium hover:bg-input/50 has-focus-visible:ring-3 has-focus-visible:ring-ring/50 ${BUTTON}`}>
            匯入<span className="sr-only">自選股清單</span>
            <input type="file" accept=".txt,.csv,text/plain,text/csv" onChange={upload} className="sr-only" />
          </label>
        </SettingRow>
      </Group>
      <p role="status" className="mt-2 px-1 text-sm text-zinc-200 empty:hidden">{message}</p>
    </div>
  )
}
