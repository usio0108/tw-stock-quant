import { History } from "lucide-react"
import { InfoPopover } from "@/components/info-popover"
import { formatDate, formatDateTime } from "@/lib/utils"

// 資料時間，固定放在卡片或區塊標題列的右側。只放圖示省版面，滑過或點按時顯示時間。
// 不用「重新整理」的圖示，免得被當成按了會更新。來源只給日期時不補時間。
export function UpdatedAt({ value }: { value: string }) {
  const text = `更新時間 ${value.includes("T") ? formatDateTime(value) : formatDate(value)}`
  return (
    <InfoPopover label={text} trigger={<History size={14} aria-hidden="true" />}
      className="-m-2 shrink-0 cursor-help p-2 text-zinc-400 hover:text-zinc-100 max-md:-m-3 max-md:p-3">
      <span className="tabular-nums">{text}</span>
    </InfoPopover>
  )
}
