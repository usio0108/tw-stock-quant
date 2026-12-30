"use client"

import { useEffect, useId, useRef, useState } from "react"
import { Search } from "lucide-react"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import type { TickerSearchResult } from "@/lib/types"

// 代碼或名稱關鍵字搜尋，debounce 200ms 打 /api/stock/search（真實資料：twstock 本地代碼表）。
// 不內建導頁邏輯——選到結果或直接按 Enter/搜尋鈕時呼叫 onSelect，由呼叫端決定要切換
// 目前頁面的 activeTicker 還是 router.push 到新頁面。
export function TickerSearch({
  onSelect,
  placeholder = "輸入代碼或名稱，例如 2330 或 台積電",
  id,
}: {
  onSelect: (ticker: string) => void
  placeholder?: string
  id?: string
}) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  const listId = `${inputId}-results`
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<TickerSearchResult[]>([])
  const [resultsFor, setResultsFor] = useState("") // 結果是哪個字查到的，還沒跟上輸入時不能選
  const [message, setMessage] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [highlighted, setHighlighted] = useState(0)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const q = query.trim()
    setMessage(null)
    if (!q) {
      setResults([])
      setOpen(false)
      return
    }
    const ctrl = new AbortController()
    const timer = setTimeout(() => {
      fetch(`/api/stock/search?q=${encodeURIComponent(q)}`, { signal: ctrl.signal })
        .then((res) => (res.ok ? (res.json() as Promise<TickerSearchResult[]>) : []))
        .then((data) => {
          setResults(data)
          setResultsFor(q)
          setOpen(data.length > 0)
          setHighlighted(0)
        })
        .catch(() => {})
    }, 200)
    return () => {
      clearTimeout(timer)
      ctrl.abort()
    }
  }, [query])

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener("mousedown", onClickOutside)
    return () => document.removeEventListener("mousedown", onClickOutside)
  }, [])

  const submission = useRef(0) // 送出後又改了字或選了別檔，先前的查詢就作廢
  function pick(ticker: string) {
    submission.current++
    setOpen(false)
    setQuery("")
    onSelect(ticker)
  }

  // 還沒選建議就送出：代碼直接開，名稱先查出代碼
  async function submitRaw() {
    const q = query.trim().replace(/\.TWO?$/i, "")
    if (!q) return
    if (/^\d{4,6}[A-Z]?\d?$/i.test(q)) return pick(q.toUpperCase())
    const turn = ++submission.current
    try {
      const res = await fetch(`/api/stock/search?q=${encodeURIComponent(q)}`)
      if (!res.ok) throw new Error()
      const found: TickerSearchResult[] = await res.json()
      if (turn !== submission.current) return
      const best = found.find((r) => r.name === q) ?? found[0]
      if (best) pick(best.ticker)
      else setMessage(`找不到「${q}」，請確認代碼或名稱`)
    } catch {
      if (turn === submission.current) setMessage("暫時無法搜尋，請稍後再試")
    }
  }

  const fresh = open && resultsFor === query.trim() // 還沒跟上輸入的舊建議不能選
  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault()
      setHighlighted((h) => Math.max(0, Math.min(h + 1, results.length - 1)))
    } else if (e.key === "ArrowUp") {
      e.preventDefault()
      setHighlighted((h) => Math.max(h - 1, 0))
    } else if (e.key === "Enter") {
      if (e.nativeEvent?.isComposing) return // 中文輸入法選字中的 Enter
      if (fresh && results[highlighted]) pick(results[highlighted].ticker)
      else submitRaw()
    } else if (e.key === "Escape") {
      setOpen(false)
    }
  }

  return (
    <div ref={containerRef} className="relative">
      <div className="flex gap-1.5">
        <Input
          id={inputId}
          aria-label="股票代碼或名稱"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={fresh}
          aria-controls={fresh ? listId : undefined}
          aria-activedescendant={fresh && results[highlighted] ? `${listId}-${highlighted}` : undefined}
          value={query}
          onChange={(e) => { submission.current++; setQuery(e.target.value) }}
          onKeyDown={handleKeyDown}
          onFocus={() => results.length > 0 && setOpen(true)}
          placeholder={placeholder}
          className="bg-zinc-900 border-zinc-700 text-sm h-11"
        />
        <Button
          size="sm"
          variant="outline"
          aria-label="搜尋股票代碼"
          className="h-11 w-11 px-0 border-zinc-700 shrink-0"
          onClick={submitRaw}
        >
          <Search size={14} />
        </Button>
      </div>
      {message && <p role="alert" className="mt-1.5 text-[0.8125rem] text-amber-300">{message}</p>}
      {fresh && (
        <div id={listId} role="listbox" aria-label="股票搜尋結果" className="absolute z-20 mt-1 w-full rounded-md border border-zinc-800 bg-zinc-900 shadow-lg overflow-hidden">
          {results.map((r, i) => (
            <button
              key={r.ticker}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === highlighted}
              tabIndex={-1}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(r.ticker)}
              onMouseEnter={() => setHighlighted(i)}
              className={`flex w-full items-center gap-2 px-3 py-2.5 min-h-11 text-left text-sm transition-colors ${
                i === highlighted ? "bg-zinc-800 text-white" : "text-zinc-300"
              }`}
            >
              <span className="text-muted-foreground shrink-0">{r.ticker}</span>
              <span className="truncate">{r.name}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
