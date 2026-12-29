"use client"

import { LoadError, Panel } from "@/components/panel"
import { NewsList } from "@/components/news-list"
import { Skeleton } from "@/components/ui/skeleton"
import type { NewsItem } from "@/lib/types"
import { useApi } from "@/lib/use-api"

export function MarketNewsSection({ refreshKey }: { refreshKey: number }) {
  const { data, failed, retry } = useApi<{ items: NewsItem[] }>("/api/market/news", refreshKey)
  return (
    <Panel id="news" title="財經快訊" note="中央通訊社">
      <div className="max-h-120 overflow-y-auto px-4">
        {data ? <NewsList items={data.items} /> : failed ? <LoadError what="新聞" retry={retry} /> : <Skeleton className="my-4 h-64 bg-zinc-800" />}
      </div>
    </Panel>
  )
}
