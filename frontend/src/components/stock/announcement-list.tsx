"use client"

import { useEffect, useState } from "react"
import { Term } from "@/components/info-popover"
import type { AnnouncementHistory } from "@/lib/types"
import { HELP } from "@/lib/help"
import { formatDate, formatTimeShort } from "@/lib/utils"

export function AnnouncementList({ ticker }: { ticker: string }) {
  const [data, setData] = useState<AnnouncementHistory | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const ctrl = new AbortController()
    setData(null)
    setError(false)
    fetch(`/api/stock/${ticker}/announcements`, { signal: ctrl.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error("unavailable")
        const json: AnnouncementHistory = await res.json()
        if (!ctrl.signal.aborted) setData(json)
      })
      .catch(() => { if (!ctrl.signal.aborted) setError(true) })
    return () => ctrl.abort()
  }, [ticker])

  return (
    <section aria-labelledby="announcement-heading" className="surface p-4">
      <h3 id="announcement-heading" className="font-medium text-zinc-100"><Term help={HELP.announcements} className="text-base text-zinc-100">公司重大訊息</Term></h3>
      <p className="my-2 text-xs leading-relaxed text-zinc-400">
        公司依規定自行公告的內容，每天凌晨同步一次，所以看不到今天剛發布的。
        {data?.covered_from && `資料自 ${formatDate(data.covered_from)} 起，最多列 50 則。`}
      </p>
      {error ? <p role="alert" className="text-sm text-zinc-400">暫時無法載入重大訊息。</p>
        : !data ? <p role="status" className="text-sm text-zinc-400">正在載入重大訊息…</p>
        : !data.covered_from ? <p className="text-sm text-zinc-400">還沒有同步過重大訊息。</p>
        : !data.records.length ? <p className="text-sm text-zinc-400">這段期間沒有重大訊息。</p>
        : <ul className="divide-y divide-zinc-800">{data.records.map((item) => (
          <li key={`${item.spoken_at}-${item.title}`} className="py-3 text-sm">
            <p className="text-xs tabular-nums text-muted-foreground">{formatTimeShort(item.spoken_at)}</p>
            {item.detail ? <details>
              <summary className="cursor-pointer leading-snug text-zinc-200">{item.title}</summary>
              <p className="mt-2 whitespace-pre-line text-xs leading-relaxed text-zinc-400">{item.detail}</p>
            </details> : <p className="leading-snug text-zinc-200">{item.title}</p>}
          </li>
        ))}</ul>}
    </section>
  )
}
