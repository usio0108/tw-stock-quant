import type { ReactNode } from "react"
import { UpdatedAt } from "@/components/updated-at"
import { cn } from "@/lib/utils"

/** 共用區塊：細框、標題列、右側資料時間。相關數字放同一塊，用分隔線隔開，不要一個數字一張卡。 */
export function Panel({ id, title, note, updated, children, className }: {
  id?: string; title: ReactNode; note?: ReactNode; updated?: string | null; children: ReactNode; className?: string
}) {
  return (
    <section id={id} className={cn("min-w-0 scroll-mt-4 rounded-md border border-zinc-800 bg-zinc-900", className)}>
      <div className="flex min-h-11 items-center justify-between gap-2 border-b border-zinc-800 px-4">
        <h2 className="text-[0.9375rem] font-semibold text-zinc-100">
          {title}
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
