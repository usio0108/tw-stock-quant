"use client"

import { useEffect, useState } from "react"
import { Term } from "@/components/info-popover"
import { Skeleton } from "@/components/ui/skeleton"
import { NewsList } from "@/components/news-list"
import { AnnouncementList } from "@/components/stock/announcement-list"
import type { NewsItem } from "@/lib/types"
import { HELP } from "@/lib/help"

const heading = <h3 className="font-medium text-zinc-100"><Term help={HELP.stockNews} className="text-base text-zinc-100">媒體新聞</Term> <span className="text-xs font-normal text-zinc-400">最近 3 天</span></h3>

export function NewsTab({ ticker }: { ticker: string }) {
  return <div className="space-y-3"><AnnouncementList ticker={ticker} /><MediaNews ticker={ticker} /></div>
}

function MediaNews({ ticker }: { ticker: string }) {
  const [items, setItems] = useState<NewsItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    setItems(null)
    setError(null)
    fetch(`/api/stock/${ticker}/news`, { signal: ctrl.signal })
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok) throw new Error(json.error ?? "Unknown error")
        setItems(json.items)
      })
      .catch((e: unknown) => {
        if (e instanceof Error && e.name === "AbortError") return
        setError(e instanceof Error ? e.message : "Failed to load data")
      })
    return () => ctrl.abort()
  }, [ticker])

  if (error) {
    return (
      <div className="surface space-y-2 p-4">
        {heading}
        <div className="flex items-center justify-center h-14 text-sm text-muted-foreground">
          暫時無法載入新聞（資料服務可能未啟動）
        </div>
      </div>
    )
  }

  if (!items) {
    return (
      <div className="surface space-y-2 p-4">
        {heading}
        {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-14 bg-zinc-800" />)}
      </div>
    )
  }

  return (
    <div className="surface space-y-2 p-4">
      {heading}
      <NewsList items={items} />
    </div>
  )
}
