import { formatDate, formatDateTime, formatTimeShort } from "@/lib/utils"

// 資料時間，固定放在卡片或區塊標題列的右側。來源只給日期時不補時間。
// compact 給窄卡片用：有時間就省略年份，完整時間在滑鼠停留時顯示。
export function UpdatedAt({ value, compact = false }: { value: string; compact?: boolean }) {
  const hasTime = value.includes("T")
  const full = hasTime ? formatDateTime(value) : formatDate(value)
  return (
    <span title={`資料時間 ${full}`}
      className={`shrink-0 whitespace-nowrap tabular-nums text-muted-foreground ${compact ? "text-[10px]" : "text-xs"}`}>
      update: {compact && hasTime ? formatTimeShort(value) : full}
    </span>
  )
}
