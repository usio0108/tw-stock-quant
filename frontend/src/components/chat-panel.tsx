"use client"

import { useEffect, useRef, useState, type KeyboardEvent } from "react"
import { usePathname } from "next/navigation"
import { ArrowUp, Check, ChevronDown, Copy, RotateCcw, Sparkles, Square, SquarePen, X } from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { BRIDGE_URL, MAX_CHARS, TOOL_LABELS, readEvents, type ChatMessage } from "@/lib/chat"
import type { Settings } from "@/lib/settings"
import { openSettings } from "@/lib/settings-dialog"
import { cn } from "@/lib/utils"

interface Turn extends ChatMessage { tools?: string[]; error?: string }

const STORE = "chat"
const FOCUS = "outline-none focus-visible:ring-2 focus-visible:ring-ring"
const ICON_BUTTON = cn("flex size-9 items-center justify-center rounded-lg text-zinc-400 hover:bg-white/8 hover:text-white max-md:size-11", FOCUS)

function suggestions(pathname: string) {
  const ticker = pathname.match(/^\/stock\/(\w+)/)?.[1]
  if (ticker) return [`${ticker} 符合選股條件嗎？差在哪裡？`, `${ticker} 最近有什麼消息？`, `${ticker} 的本益比算貴嗎？`]
  if (pathname.startsWith("/screening")) return ["今天的名單裡，哪幾檔法人也在買？", "這些選股規則過去真的有用嗎？", "基本面和技術面各看什麼？"]
  return ["現在大盤環境怎麼樣？", "今天哪些類股最強？", "選股名單有哪些？"]
}

/** 分頁關掉就清掉；存不進去也不影響使用 */
function loadTurns(): Turn[] {
  try { return JSON.parse(sessionStorage.getItem(STORE) ?? "[]") } catch { return [] }
}

export function ChatPanel({ via, cli, ready }: { via: "api" | "cli"; cli: Settings["cli"]; ready: boolean }) {
  const pathname = usePathname()
  const [open, setOpen] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [draft, setDraft] = useState("")
  const [busy, setBusy] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const list = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const wasOpen = useRef(false)
  const pinned = useRef(true) // 使用者往上捲去看舊內容時，不要硬拉回底部

  useEffect(() => setTurns(loadTurns()), [])
  useEffect(() => {
    if (pinned.current) list.current?.scrollTo({ top: list.current.scrollHeight })
    if (!busy) try { sessionStorage.setItem(STORE, JSON.stringify(turns)) } catch { /* 只是下次打開看不到舊對話 */ }
  }, [turns, busy, open])
  useEffect(() => {
    if (open) input.current?.focus()
    else if (wasOpen.current) launcher.current?.focus() // 關閉後焦點回到按鈕
    wasOpen.current = open
  }, [open])
  useEffect(() => () => abort.current?.abort(), [])

  async function ask(text: string, before = turns) {
    const question = text.trim()
    if (!question || busy) return
    const history = [...before.filter((turn) => turn.text), { role: "user" as const, text: question }]
    const update = (change: (turn: Turn) => Turn) => setTurns((old) => [...old.slice(0, -1), change(old.at(-1)!)])
    pinned.current = true
    setDraft("")
    setBusy(true)
    setTurns([...before, { role: "user", text: question }, { role: "assistant", text: "", tools: [] }])
    const controller = (abort.current = new AbortController())
    try {
      const response = await fetch(via === "api" ? "/api/chat" : `${BRIDGE_URL}/chat`, {
        method: "POST", signal: controller.signal, headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: history.map(({ role, text }) => ({ role, text })), page: pathname, ...(via === "cli" && { agent: cli }) }),
      })
      if (!response.ok || !response.body) throw new Error((await response.json().catch(() => ({}))).error ?? "回答時發生錯誤，請再試一次。")
      for await (const event of readEvents(response.body)) {
        if (event.type === "text") update((turn) => ({ ...turn, text: turn.text + event.text.replaceAll("\u200b", "") })) // 模型偶爾送出看不見的空白字元
        // 查資料前後的文字分段，不要黏在一起
        else if (event.type === "tool") update((turn) => ({ ...turn, text: turn.text.trim() && `${turn.text.trimEnd()}\n\n`, tools: [...(turn.tools ?? []), event.name] }))
        else update((turn) => ({ ...turn, error: event.message }))
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        const offline = error instanceof TypeError // fetch 連不上時丟的
        update((turn) => ({ ...turn, error: offline && via === "cli" ? "這台電腦的 CLI 沒有在執行。請到「設定 → AI agent」按「尋找」，再問一次。" : offline ? "連線中斷，請再試一次。" : (error as Error).message }))
      }
    } finally {
      setBusy(false)
    }
  }

  function retry() {
    const last = turns.findLastIndex((turn) => turn.role === "user")
    ask(turns[last].text, turns.slice(0, last))
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // 注音、拼音選字時的 Enter 不能當成送出
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    ask(draft)
  }

  if (!open) {
    return (
      <button ref={launcher} type="button" onClick={() => setOpen(true)} aria-label="打開 AI 聊天"
        className={cn("fixed bottom-5 right-5 z-40 flex h-12 items-center gap-2 rounded-full border border-white/10 bg-zinc-800 pl-4 pr-5 text-sm font-medium text-white shadow-xl shadow-black/40 transition hover:-translate-y-0.5 hover:bg-zinc-700 max-md:bottom-18 max-md:right-4", FOCUS)}>
        <Sparkles size={17} aria-hidden="true" className="text-sky-400" />問 AI
      </button>
    )
  }

  return (
    <section role="dialog" aria-label="AI 聊天" onKeyDown={(event) => { if (event.key === "Escape" && !event.nativeEvent.isComposing) setOpen(false) }}
      className="fixed z-60 flex flex-col overflow-hidden bg-zinc-900 duration-200 animate-in fade-in slide-in-from-bottom-4 motion-reduce:animate-none max-md:inset-0 md:bottom-5 md:right-5 md:h-[min(44rem,calc(100dvh-2.5rem))] md:w-[27rem] md:rounded-3xl md:border md:border-white/10 md:shadow-2xl md:shadow-black/60">
      <header className="flex items-center gap-1 border-b border-white/6 py-2 pl-5 pr-2">
        <Sparkles size={16} aria-hidden="true" className="text-sky-400" />
        <h2 className="ml-1.5 mr-auto text-[0.9375rem] font-semibold text-white">AI 助理</h2>
        {turns.length > 0 && <button type="button" onClick={() => { abort.current?.abort(); setTurns([]); input.current?.focus() }} aria-label="開始新對話" title="開始新對話" className={ICON_BUTTON}><SquarePen size={17} aria-hidden="true" /></button>}
        <button type="button" onClick={() => setOpen(false)} aria-label="關閉聊天" className={ICON_BUTTON}><X size={18} aria-hidden="true" /></button>
      </header>

      <div ref={list} onScroll={({ currentTarget: el }) => { pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60 }} className="flex-1 overflow-y-auto overscroll-contain px-5 py-5">
        {turns.length === 0 ? (
          <div className="flex min-h-full flex-col justify-end">
            <p className="text-2xl font-semibold tracking-tight text-white">想了解什麼？</p>
            <p className="mt-1.5 text-sm leading-relaxed text-zinc-400">會用網站的資料回答，也能解釋選股規則過去有沒有用。</p>
            <ul className="mt-6 space-y-2">
              {suggestions(pathname).map((text) => (
                <li key={text}>
                  <button type="button" disabled={!ready} onClick={() => ask(text)}
                    className={cn("w-full rounded-2xl border border-white/8 bg-white/3 px-4 py-3 text-left text-sm text-zinc-200 transition-colors hover:border-white/16 hover:bg-white/6 disabled:opacity-50", FOCUS)}>{text}</button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <ol className="space-y-6">
            {turns.map((turn, i) => (
              <li key={i}>
                {turn.role === "user"
                  ? <p className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap break-words rounded-3xl rounded-br-lg bg-zinc-700/70 px-4 py-2.5 text-[0.9375rem] leading-relaxed text-white">{turn.text}</p>
                  : <Answer turn={turn} running={busy && i === turns.length - 1} onRetry={!busy && i === turns.length - 1 ? retry : undefined} />}
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="px-3 pb-3">
        {!ready && <p className="mb-2 px-2 text-sm text-amber-300">AI 還沒設定好，請到<button type="button" onClick={() => openSettings("ai")} className="text-sky-400 hover:underline">設定</button>。</p>}
        <form onSubmit={(event) => { event.preventDefault(); ask(draft) }} className="flex items-end gap-2 rounded-3xl border border-white/10 bg-zinc-800/80 p-1.5 pl-4 transition-colors focus-within:border-white/25">
          <textarea ref={input} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={onKeyDown} disabled={!ready} rows={1} maxLength={MAX_CHARS}
            aria-label="輸入問題" placeholder="問股票、名單或策略"
            className="field-sizing-content max-h-40 min-h-9 flex-1 resize-none bg-transparent py-2 text-[0.9375rem] leading-snug text-white outline-none placeholder:text-zinc-500 max-md:text-base" />
          {busy
            ? <button type="button" onClick={() => abort.current?.abort()} aria-label="停止回答" className={cn("flex size-9 shrink-0 items-center justify-center rounded-full bg-white text-zinc-900 max-md:size-11", FOCUS)}><Square size={12} fill="currentColor" aria-hidden="true" /></button>
            : <button type="submit" disabled={!draft.trim() || !ready} aria-label="送出" className={cn("flex size-9 shrink-0 items-center justify-center rounded-full bg-white text-zinc-900 transition-colors disabled:bg-zinc-700 disabled:text-zinc-500 max-md:size-11", FOCUS)}><ArrowUp size={18} aria-hidden="true" /></button>}
        </form>
        <p className="mt-2 text-center text-xs text-zinc-500">AI 可能出錯，不是投資建議</p>
      </div>
    </section>
  )
}

function Answer({ turn, running, onRetry }: { turn: Turn; running: boolean; onRetry?: () => void }) {
  const [copied, setCopied] = useState(false)
  const tools = turn.tools ?? []
  const label = (name: string) => TOOL_LABELS[name] ?? "查資料"
  const working = running && (!turn.text || turn.text.endsWith("\n\n"))

  async function copy() {
    await navigator.clipboard.writeText(turn.text.trim()).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }, () => {})
  }

  return (
    <div className="min-w-0">
      {!running && tools.length > 0 && (
        <details className="group mb-3 text-[0.8125rem] text-zinc-400">
          <summary className={cn("flex w-fit cursor-pointer list-none items-center gap-1 rounded-md hover:text-zinc-200 [&::-webkit-details-marker]:hidden", FOCUS)}>
            查了 {tools.length} 次資料<ChevronDown size={14} aria-hidden="true" className="transition-transform group-open:rotate-180" />
          </summary>
          <ol className="mt-2 space-y-1.5 border-l border-white/10 pl-3">{tools.map((name, i) => <li key={i}>{label(name)}</li>)}</ol>
        </details>
      )}
      {turn.text.trim() && (
        <div className="space-y-3 break-words text-[0.9375rem] leading-[1.7] text-zinc-200 [&_a]:text-sky-400 [&_a]:underline [&_h1]:font-semibold [&_h1]:text-white [&_h2]:font-semibold [&_h2]:text-white [&_h3]:font-semibold [&_h3]:text-white [&_li]:mt-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_strong]:font-semibold [&_strong]:text-white [&_ul]:list-disc [&_ul]:pl-5 [&_li]:marker:text-zinc-500 [&_code]:rounded [&_code]:bg-white/8 [&_code]:px-1">
          {/* 不載入圖片：回答可能受新聞內容影響，圖片網址會把資料帶出去 */}
          <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]} components={{
            a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
            table: ({ children }) => <div className="overflow-x-auto rounded-xl border border-white/8"><table className="w-full text-[0.8125rem] tabular-nums [&_td]:border-t [&_td]:border-white/6 [&_td]:px-3 [&_td]:py-2 [&_th]:whitespace-nowrap [&_th]:bg-white/4 [&_th]:px-3 [&_th]:py-2 [&_th]:text-left [&_th]:font-medium [&_th]:text-zinc-300">{children}</table></div>,
          }}>{turn.text}</Markdown>
        </div>
      )}
      <p role="status" className="empty:hidden">
        {working && <span className="mt-3 flex items-center gap-2 text-sm text-zinc-400 first:mt-0">
          <span aria-hidden="true" className="size-2 animate-pulse rounded-full bg-sky-400 motion-reduce:animate-none" />
          {tools.length ? `正在${label(tools.at(-1)!)}…` : "思考中…"}
        </span>}
      </p>
      {turn.error && <p role="alert" className="mt-3 rounded-2xl bg-amber-400/8 px-4 py-3 text-sm leading-relaxed text-amber-200 first:mt-0">{turn.error}</p>}
      {!running && !turn.text.trim() && !turn.error && <p className="text-sm text-zinc-500">已停止</p>}
      {!running && (
        <div className="-ml-2 mt-1.5 flex">
          {turn.text.trim() && <button type="button" onClick={copy} aria-label={copied ? "已複製" : "複製回答"} title="複製" className={cn(ICON_BUTTON, "size-8")}>{copied ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}</button>}
          {onRetry && <button type="button" onClick={onRetry} aria-label="重新回答" title="重新回答" className={cn(ICON_BUTTON, "size-8")}><RotateCcw size={15} aria-hidden="true" /></button>}
        </div>
      )}
    </div>
  )
}
