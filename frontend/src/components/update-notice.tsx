"use client"

import { useEffect, useState } from "react"
import { Download, X } from "lucide-react"
import type { VersionStatus } from "@/lib/types"

const KEY = "dismissed-version"
const CHECK_MS = 6 * 3600_000 // 分頁一直開著也會再檢查
const HELP = "https://github.com/usio0108/tw-stock-quant#更新"

/** 有新版時顯示在頁面最上方；關掉後，同一版不再提醒 */
export function UpdateNotice() {
  const [latest, setLatest] = useState<string | null>(null)

  useEffect(() => {
    const check = async () => {
      // 檢查失敗就不提醒，不影響使用網站
      const status: VersionStatus | null = await fetch("/api/version").then((res) => (res.ok ? res.json() : null)).catch(() => null)
      if (status) setLatest(status.update_available && localStorage.getItem(KEY) !== status.latest ? status.latest : null)
    }
    check()
    const timer = setInterval(check, CHECK_MS)
    return () => clearInterval(timer)
  }, [])

  if (!latest) return null
  return (
    <div role="status" className="flex items-center gap-3 border-b border-sky-400/25 bg-sky-400/10 py-1 pl-4 pr-1 text-sm text-zinc-100 md:pl-6">
      <Download size={16} aria-hidden="true" className="shrink-0 text-sky-300" />
      <p className="min-w-0 flex-1 py-1.5">
        有新版 {latest} 可以更新。Windows 請雙擊 update.cmd，資料會保留。
        <a href={HELP} target="_blank" rel="noreferrer" className="ml-1.5 text-sky-300 underline underline-offset-4 hover:text-sky-200">其他更新方式</a>
      </p>
      <button type="button" aria-label="這一版不再提醒" onClick={() => { localStorage.setItem(KEY, latest); setLatest(null) }}
        className="flex size-11 shrink-0 items-center justify-center rounded-lg text-zinc-300 hover:bg-white/8 hover:text-white">
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  )
}
