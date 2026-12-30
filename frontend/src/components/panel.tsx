import type { ReactNode } from "react"
import { Term } from "@/components/info-popover"
import { UpdatedAt } from "@/components/updated-at"
import { cn } from "@/lib/utils"

/** 共用區塊：圖表、表格、清單用。單一數字用 StatCard。 */
export function Panel({ id, title, help, note, updated, children, className }: {
  id?: string; title: ReactNode; help?: string; note?: ReactNode; updated?: string | null; children: ReactNode; className?: string
}) {
  return (
    <section id={id} className={cn("surface min-w-0 scroll-mt-4", className)}>
      <div className="flex items-center justify-between gap-2 px-4 pt-3.5 pb-1">
        <h2 className="text-[0.9375rem] font-semibold text-zinc-100">
          {help ? <Term help={help} className="text-[0.9375rem] text-zinc-100">{title}</Term> : title}
          {note && <span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">{note}</span>}
        </h2>
        {updated && <UpdatedAt value={updated} />}
      </div>
      {children}
    </section>
  )
}

export function LoadError({ what, retry }: { what: string; retry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-4 text-sm text-amber-300">
      <span>暫時無法載入{what}</span>
      {retry && (
        <button type="button" onClick={retry} className="min-h-8 rounded border border-zinc-700 px-3 text-[0.8125rem] text-zinc-200 hover:bg-zinc-800">
          重試
        </button>
      )}
    </div>
  )
}

/** 手動或自動更新失敗、畫面還留著上次的資料時顯示 */
export function StaleNote({ className }: { className?: string }) {
  return <p role="status" className={cn("text-[0.8125rem] text-amber-300", className)}>更新失敗，顯示的是上次成功的資料</p>
}
