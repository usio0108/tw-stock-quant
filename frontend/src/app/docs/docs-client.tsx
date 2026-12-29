"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { ArrowUpRight, ChevronDown, Search, TriangleAlert, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { DATA_SECTIONS, STATUS_DESCRIPTIONS, type DataEntry, type DataStatus } from "@/lib/data-sources"
import { cn } from "@/lib/utils"

// 不用紅綠，免得和漲跌混淆；大多數是真實資料，用灰色，需要留意的才上色
const STATUS_STYLE: Record<DataStatus, string> = {
  真實: "bg-zinc-400/10 text-zinc-300",
  估算: "bg-sky-400/12 text-sky-300",
  示範資料: "bg-amber-400/12 text-amber-300",
}
const STATUSES = Object.keys(STATUS_STYLE) as DataStatus[]

function StatusBadge({ status }: { status: DataStatus }) {
  return (
    <span className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-[0.8125rem]", STATUS_STYLE[status])}>{status}</span>
  )
}

function EntryCard({ entry, open }: { entry: DataEntry; open: boolean }) {
  return (
    <details id={entry.id} open={open} className="surface group scroll-mt-6">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-3 rounded-2xl px-4 py-1 hover:bg-white/3 [&::-webkit-details-marker]:hidden">
        <h3 className="min-w-0 flex-1 text-[0.9375rem] font-medium text-zinc-100">{entry.name}</h3>
        <Link href={entry.href} aria-label={`前往畫面上的${entry.name}`}
          className="flex min-h-11 shrink-0 items-center gap-0.5 text-[0.8125rem] text-sky-400 hover:underline">
          前往<ArrowUpRight size={13} aria-hidden="true" />
        </Link>
        <StatusBadge status={entry.status} />
        <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-zinc-400 transition-transform group-open:rotate-180" />
      </summary>
      <div className="space-y-3 px-4 pb-4 pt-1">
        <p className="text-sm leading-relaxed text-zinc-200">{entry.meaning}</p>
        <dl className="grid grid-cols-[2.5rem_1fr] gap-x-3 gap-y-1.5 text-[0.8125rem] leading-relaxed">
          <dt className="text-zinc-400">來源</dt>
          <dd className="min-w-0 break-words text-zinc-300">{entry.source}</dd>
          <dt className="text-zinc-400">單位</dt>
          <dd className="min-w-0 break-words text-zinc-300">{entry.unit}</dd>
        </dl>
        {entry.caveats.length > 0 && (
          <div className="border-t border-white/6 pt-3">
            <p className="flex items-center gap-1.5 text-[0.8125rem] font-medium text-zinc-200">
              <TriangleAlert size={13} aria-hidden="true" className="text-amber-300" />
              注意事項
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[0.8125rem] leading-relaxed text-zinc-400">
              {entry.caveats.map((caveat) => (
                <li key={caveat}>{caveat}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  )
}

function matches(entry: DataEntry, terms: string[]) {
  const haystack = `${entry.name}\n${entry.meaning}\n${entry.source}`.toLowerCase()
  return terms.every((term) => haystack.includes(term))
}

export function DocsClient() {
  const [query, setQuery] = useState("")
  const [status, setStatus] = useState<DataStatus | null>(null)
  const terms = useMemo(() => query.toLowerCase().split(/\s+/).filter(Boolean), [query])

  const sections = useMemo(
    () =>
      DATA_SECTIONS.map((section) => ({
        ...section,
        entries: section.entries.filter((entry) => (!status || entry.status === status) && matches(entry, terms)),
      })).filter((section) => section.entries.length > 0),
    [terms, status],
  )

  const total = sections.reduce((sum, section) => sum + section.entries.length, 0)
  const statusCounts = STATUSES.map((status) => ({
    status,
    count: DATA_SECTIONS.flatMap((section) => section.entries).filter((entry) => entry.status === status).length,
  }))

  const tocLinks = (
    <ul className="space-y-0.5">
      {sections.map((section) => (
        <li key={section.id}>
          <a
            href={`#${section.id}`}
            className="flex min-h-11 items-center justify-between gap-2 rounded-lg px-2.5 text-sm text-zinc-400 transition-colors hover:bg-white/5 hover:text-white"
          >
            <span>{section.title}</span>
            <span className="text-xs tabular-nums text-zinc-400">{section.entries.length}</span>
          </a>
        </li>
      ))}
    </ul>
  )

  return (
    <div className="mx-auto max-w-[80rem] space-y-4 px-4 py-4 md:px-6">
      <div>
        <h1 className="flex h-9 items-center text-xl font-semibold text-white">資料參考書</h1>
        <p className="max-w-3xl text-sm leading-relaxed text-zinc-400">
          網站上每個數字在看什麼、資料從哪來、哪裡容易誤解。看到不熟的名稱，搜尋後點開就有說明。
        </p>
      </div>

      {/* 三種狀態：說明兼篩選，再點一次取消 */}
      <div role="group" aria-label="依資料狀態篩選" className="grid gap-3 sm:grid-cols-3">
        {statusCounts.map((item) => (
          <button key={item.status} type="button" aria-pressed={status === item.status} onClick={() => setStatus(status === item.status ? null : item.status)}
            className={cn("surface flex cursor-pointer flex-col items-start px-4 py-3.5 text-left outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
              status === item.status ? "surface-selected" : "hover:brightness-115")}>
            <span className="flex items-center gap-2">
              <StatusBadge status={item.status} />
              <span className="text-[0.8125rem] tabular-nums text-zinc-400">{item.count} 筆</span>
            </span>
            <span className="mt-2 block text-[0.8125rem] leading-relaxed text-zinc-400">{STATUS_DESCRIPTIONS[item.status]}</span>
          </button>
        ))}
      </div>

      {/* 搜尋 */}
      <div className="max-w-md">
        <label htmlFor="docs-search" className="sr-only">搜尋名稱、意義或來源</label>
        <div className="relative">
          <Search size={14} aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
          <Input
            id="docs-search"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜尋，例如 RSI、本益比、融資"
            className="h-11 pl-9 pr-11"
          />
          {query && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="清除搜尋"
              onClick={() => setQuery("")}
              className="absolute right-0.5 top-1/2 size-10 -translate-y-1/2 text-zinc-400"
            >
              <X size={14} />
            </Button>
          )}
        </div>
        <p role="status" className="mt-1.5 px-1 text-[0.8125rem] text-zinc-400">
          {terms.length > 0 || status ? `找到 ${total} 筆` : `共 ${total} 筆`}
        </p>
      </div>

      <div className="gap-4 lg:grid lg:grid-cols-[13rem_minmax(0,1fr)]">
        {/* 目錄：手機收合成可展開的選單，桌機固定在左側 */}
        <aside className="mb-4 lg:mb-0">
          <nav aria-label="本頁目錄" className="lg:sticky lg:top-4">
            <details className="surface lg:hidden">
              <summary className="flex min-h-11 cursor-pointer items-center px-4 text-sm text-zinc-200">目錄</summary>
              <div className="px-1 pb-2">{tocLinks}</div>
            </details>
            <div className="surface hidden p-2 lg:block">
              {tocLinks}
            </div>
          </nav>
        </aside>

        {/* 內容 */}
        <div className="min-w-0 space-y-8">
          {sections.length === 0 ? (
            <div className="flex flex-col items-center gap-3 surface py-16 text-center">
              <p className="text-sm text-zinc-300">{query.trim() ? `沒有符合「${query.trim()}」的項目` : "沒有這種狀態的項目"}</p>
              <Button variant="outline" size="sm" className="border-zinc-700" onClick={() => { setQuery(""); setStatus(null) }}>
                清除條件
              </Button>
            </div>
          ) : (
            sections.map((section) => (
              <section key={section.id} id={section.id} aria-labelledby={`${section.id}-heading`} className="scroll-mt-6 space-y-4">
                <div>
                  <h2 id={`${section.id}-heading`} className="text-lg font-semibold text-white">
                    {section.title}
                    <span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">{section.route}</span>
                  </h2>
                  <p className="mt-1 text-sm leading-relaxed text-zinc-400">{section.summary}</p>
                </div>
                <div className="grid items-start gap-3 xl:grid-cols-2">
                  {section.entries.map((entry) => (
                    <EntryCard key={entry.id} entry={entry} open={terms.length > 0} />
                  ))}
                </div>
              </section>
            ))
          )}
        </div>
      </div>
    </div>
  )
}
