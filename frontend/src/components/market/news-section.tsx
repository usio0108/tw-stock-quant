"use client"

import { LoadError, Panel, StaleNote } from "@/components/panel"
import { NewsList } from "@/components/news-list"
import { Skeleton } from "@/components/ui/skeleton"
import type { NewsItem } from "@/lib/types"
import { HELP } from "@/lib/help"
import { useApi } from "@/lib/use-api"

export function MarketNewsSection({ refreshKey }: { refreshKey: number }) {
  const { data, failed, retry } = useApi<{ items: NewsItem[] }>("/api/market/news", refreshKey)
  return (
    <Panel id="news" title="財經快訊" help={HELP.marketNews} note="中央通訊社">
      {failed && data && <StaleNote className="px-4 pt-1" />}
      <div className="max-h-120 overflow-y-auto px-4">
        {data ? <NewsList items={data.items} /> : failed ? <LoadError what="新聞" retry={retry} /> : <Skeleton className="my-4 h-64 bg-zinc-800" />}
      </div>
    </Panel>
  )
}
