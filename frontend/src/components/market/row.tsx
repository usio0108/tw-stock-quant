import { Term } from "@/components/info-popover"

/** 名稱在左、數字靠右的一列；名稱可點開白話說明 */
export function Row({ label, help, value, sub, color }: { label: string; help: string; value: string; sub?: string; color: string }) {
  return (
    <div className="flex min-h-11 items-center justify-between gap-3 border-b border-zinc-800/70 last:border-b-0">
      <dt><Term help={help} className="text-sm">{label}</Term></dt>
      <dd className={`text-right text-base font-medium tabular-nums ${color}`}>
        {value}{sub && <span className="ml-2 text-sm">{sub}</span>}
      </dd>
    </div>
  )
}
