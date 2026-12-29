import { History } from "lucide-react"
import { formatDate, formatDateTime } from "@/lib/utils"

// 資料時間，固定放在卡片或區塊標題列的右側。只放圖示省版面，滑過、點按或鍵盤聚焦時顯示時間。
// 不用「重新整理」的圖示，免得被當成按了會更新。來源只給日期時不補時間。
export function UpdatedAt({ value }: { value: string }) {
  const text = `更新時間 ${value.includes("T") ? formatDateTime(value) : formatDate(value)}`
  return (
    <button type="button" aria-label={text}
      className="group/updated relative -m-2 shrink-0 cursor-help rounded p-2 text-zinc-500 hover:text-zinc-200 focus-visible:text-zinc-200 focus-visible:outline-1 focus-visible:outline-zinc-500">
      <History size={13} aria-hidden="true" />
      <span aria-hidden="true"
        className="pointer-events-none invisible absolute right-0 top-full z-20 whitespace-nowrap rounded border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs tabular-nums text-zinc-200 group-hover/updated:visible group-focus/updated:visible">
        {text}
      </span>
    </button>
  )
}
