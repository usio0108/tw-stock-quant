import type { ReactNode } from "react"
import { Badge } from "@/components/ui/badge"
import { Term } from "@/components/info-popover"
import { UpdatedAt } from "@/components/updated-at"
import { changeTone, cn } from "@/lib/utils"

interface StatCardProps {
  label: string
  value: string
  size?: "default" | "lg"
  sub?: string
  change?: { text: string; value: number | null | undefined } // 漲跌標籤，依正負上色
  badge?: {
    text: string
    variant?: "default" | "secondary" | "destructive" | "outline"
    // 蓋掉 variant 預設色，畫面上真的需要紅漲綠跌配色時用（shadcn variant 沒有「綠色」選項）
    className?: string
  }
  valueClassName?: string
  hint?: string
  help?: string // 較長的說明，滑過或點按名稱時顯示
  updated?: string // 資料日期或時間，顯示在右上角
  // 用於非漲跌類的色階指標（例如景氣燈號），用小色點跟「紅漲綠跌」的文字配色做區隔，
  // 避免使用者誤把這個顏色當成漲跌方向。傳入 bg-* 的 Tailwind class。
  dot?: string
  className?: string
  children?: ReactNode
}

export function StatCard({ label, value, size = "default", sub, change, badge, valueClassName, hint, help, updated, dot, className, children }: StatCardProps) {
  return (
    <div className={cn("surface min-w-0 px-4 py-3.5", className)}>
      <div className="flex items-center justify-between gap-1">
        {help ? <Term help={help}>{label}</Term> : <p className="text-[0.8125rem] text-zinc-400">{label}</p>}
        {updated && <UpdatedAt value={updated} />}
      </div>
      <div className={cn("mt-1.5 flex gap-x-2 gap-y-1", size === "lg" ? "flex-col items-start" : "flex-wrap items-center")}>
        <span className={cn("font-semibold tabular-nums text-white", size === "lg" ? "text-[1.75rem] leading-9 tracking-[-0.025em]" : "text-xl leading-7 tracking-[-0.015em]", valueClassName)}>
          {dot && <span className={cn("mr-2 inline-block size-2.5 rounded-full align-[0.08em]", dot)} />}
          {value}
        </span>
        {change && <span className={cn("rounded-md px-1.5 py-0.5 text-[0.8125rem] font-medium tabular-nums", changeTone(change.value))}>{change.text}</span>}
        {sub && <span className="text-[0.8125rem] tabular-nums text-zinc-400">{sub}</span>}
        {badge && (
          <Badge variant={badge.variant ?? "default"} className={cn("ml-auto text-xs", badge.className)}>
            {badge.text}
          </Badge>
        )}
      </div>
      {children}
      {hint && <p className="mt-2 text-pretty text-[0.8125rem] leading-[1.55] text-zinc-400">{hint}</p>}
    </div>
  )
}
