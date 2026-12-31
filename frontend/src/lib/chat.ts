// 網頁聊天的共用格式：/api/chat（API key）與 scripts/agent-bridge.mjs（本機 CLI）收一樣的請求、回一樣的串流。

export interface ChatMessage { role: "user" | "assistant"; text: string }
export interface ChatRequest { messages: ChatMessage[]; page: string }

/** 串流每行一個 JSON */
export type ChatEvent =
  | { type: "text"; text: string }
  | { type: "tool"; name: string } // 開始查資料
  | { type: "error"; message: string }

export const BRIDGE_URL = "http://127.0.0.1:3939"
export const MAX_MESSAGES = 20 // 只帶最近幾則，避免越聊越貴
export const MAX_CHARS = 20_000 // 單則上限

export const TOOL_LABELS: Record<string, string> = {
  search_stocks: "搜尋股票", get_stock_price: "查股價與技術指標", get_stock_fundamentals: "查基本面", get_stock_chip: "查籌碼",
  get_stock_dividends: "查股利", get_stock_news: "查公告與新聞", get_rankings: "查排行榜", get_recommendations: "查每日推薦", get_screening: "查選股名單",
  check_stock_rules: "檢查選股規則", get_strategy: "讀策略與驗證結果", get_market: "查大盤",
}

/** 檢查外部送來的內容；不合格回 null */
export function parseChatRequest(body: unknown): ChatRequest | null {
  const { messages, page } = (body ?? {}) as Partial<ChatRequest>
  if (!Array.isArray(messages) || typeof page !== "string" || page.length > 200) return null
  const valid = messages.every((m) => (m?.role === "user" || m?.role === "assistant") && typeof m.text === "string" && m.text.length > 0 && m.text.length <= MAX_CHARS)
  if (!valid || messages.at(-1)?.role !== "user") return null
  const recent = messages.slice(-MAX_MESSAGES)
  return { messages: recent.slice(recent.findIndex((m) => m.role === "user")), page }
}

/** 逐行讀出事件；最後一行可能還沒收完，留到下一塊 */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.pipeThrough(new TextDecoderStream() as ReadableWritablePair<string, Uint8Array>).getReader()
  let rest = ""
  for (;;) {
    const { done, value } = await reader.read()
    const lines = (rest + (value ?? "")).split("\n")
    rest = done ? "" : lines.pop()!
    for (const line of lines) if (line.trim()) yield JSON.parse(line) as ChatEvent
    if (done) return
  }
}
