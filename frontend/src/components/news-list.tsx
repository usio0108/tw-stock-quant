import { Newspaper } from "lucide-react"
import type { NewsItem } from "@/lib/types"
import { formatTimeShort } from "@/lib/utils"

// 個股新聞跟大盤新聞快訊共用，都是 NewsItem[] 形狀
export function NewsList({ items }: { items: NewsItem[] }) {
  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground py-6 text-center">目前沒有相關新聞</p>
  }
  return (
    <div className="divide-y divide-zinc-800">
      {items.map((item) => (
        <div key={item.url} className="flex items-start gap-3 py-3">
          <Newspaper size={14} className="text-muted-foreground mt-0.5 shrink-0" />
          <div className="min-w-0">
            <a href={item.url} target="_blank" rel="noreferrer" className="text-sm text-zinc-200 leading-snug hover:underline">{item.title}</a>
            <p className="text-xs text-muted-foreground mt-1">{item.source} · {formatTimeShort(item.time)}</p>
          </div>
        </div>
      ))}
    </div>
  )
}
