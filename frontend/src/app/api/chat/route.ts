import Anthropic from "@anthropic-ai/sdk"
import { mcpTools, type MCPClientLike } from "@anthropic-ai/sdk/helpers/beta/mcp"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { InMemoryTransport } from "@modelcontextprotocol/sdk/inMemory.js"
import { getAiConfig, type AiConfig } from "@/lib/ai-config"
import { askOther, otherErrorMessage } from "@/lib/ai-other"
import { isLocal } from "@/lib/ai-providers"
import { parseChatRequest, type ChatEvent } from "@/lib/chat"
import { createMcpServer } from "@/lib/mcp-server"
import { getSettings } from "@/lib/server-settings"

export const dynamic = "force-dynamic"

const MAX_ROUNDS = 12 // 一個問題最多查幾輪，避免停不下來一直花錢

// scripts/agent-bridge.mjs 有同樣內容，改的時候一起改
const STYLE = `你是台股分析網站裡的助理，使用者是投資新手。
- 用繁體中文，先講結論再講理由。使用者沒有要求細節時，控制在 150 字左右。不熟的名詞用一句白話解釋。
- 數字一律來自工具，附上資料日期；查不到就直說。
- 只用簡單的 Markdown：粗體、清單、小表格。不用表情符號。`

function errorMessage(error: unknown): string {
  if (error instanceof Anthropic.AuthenticationError) return "API key 不正確或已停用，請到設定重新填寫。"
  if (error instanceof Anthropic.PermissionDeniedError || error instanceof Anthropic.NotFoundError) return "這組 API key 不能使用選擇的模型，請到設定換一個。"
  if (error instanceof Anthropic.RateLimitError) return "用量達到上限，請稍後再試。"
  if (error instanceof Anthropic.BadRequestError) return "Claude 沒有接受這次請求，可能是帳戶餘額不足。請到 Claude Console 查看。"
  if (error instanceof Anthropic.APIConnectionError) return "連不到 Claude，請檢查網路。"
  return "回答時發生錯誤，請再試一次。"
}

/** Claude 用官方 SDK */
async function* askClaude({ key, model }: AiConfig, { client, system, messages, maxRounds, signal }: Parameters<typeof askOther>[1]): AsyncGenerator<ChatEvent> {
  const { tools } = await client.listTools()
  const runner = new Anthropic({ apiKey: key! }).beta.messages.toolRunner({
    model: model!, max_tokens: 16_000, stream: true, max_iterations: maxRounds, system,
    cache_control: { type: "ephemeral" },
    // 被安全機制誤擋時自動換模型重答；只有這幾個模型支援
    ...(/^claude-(opus|sonnet)-5-[56]$/.test(model!) && { betas: ["server-side-fallback-2026-07-01" as const], fallbacks: "default" as const }),
    tools: mcpTools(tools, client as MCPClientLike),
    messages: messages.map(({ role, text }) => ({ role, content: text })),
  }, { signal })
  let stop: string | null = null
  for await (const round of runner) {
    for await (const event of round) {
      if (event.type === "content_block_start" && event.content_block.type === "tool_use") yield { type: "tool", name: event.content_block.name }
      else if (event.type === "content_block_delta" && event.delta.type === "text_delta") yield { type: "text", text: event.delta.text }
    }
    stop = (await round.finalMessage()).stop_reason
  }
  if (stop === "refusal") yield { type: "error", message: "Claude 拒絕回答這個問題，換個問法試試。" }
  else if (stop !== "end_turn") yield { type: "error", message: "回答太長或查了太多輪，先停在這裡。可以把問題拆小一點再問。" }
}

export async function POST(request: Request) {
  const { ai, provider } = await getSettings()
  const config = await getAiConfig(provider)
  const body = parseChatRequest(await request.json().catch(() => null))
  if (ai !== "api" || !config.model || !(config.key || isLocal(provider))) return Response.json({ error: "AI 還沒設定好，請到設定頁" }, { status: 401 })
  if (!body) return Response.json({ error: "問題格式不正確" }, { status: 400 })

  const encoder = new TextEncoder()
  const abort = new AbortController()
  const signal = AbortSignal.any([request.signal, abort.signal])
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (event: ChatEvent) => controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`))
      const client = new Client({ name: "web-chat", version: "1.0.0" })
      try {
        const [clientSide, serverSide] = InMemoryTransport.createLinkedPair()
        await createMcpServer().connect(serverSide)
        await client.connect(clientSide)
        const messages = body.messages.map((message) => ({ ...message }))
        messages[messages.length - 1].text += `\n\n（使用者正在看的頁面：${body.page}）`
        const ask = provider === "claude" ? askClaude : askOther
        for await (const event of ask(config, { client, system: `${STYLE}\n\n${client.getInstructions()}`, messages, maxRounds: MAX_ROUNDS, signal })) send(event)
      } catch (error) {
        if (!signal.aborted) {
          console.error(`[chat] ${provider}`, error instanceof Error ? error.message : error)
          send({ type: "error", message: provider === "claude" ? errorMessage(error) : otherErrorMessage(error, provider) })
        }
      } finally {
        await client.close().catch(() => {})
        if (!signal.aborted) controller.close()
      }
    },
    cancel: () => abort.abort(), // 使用者按停止或關掉頁面，就不再花錢
  })
  return new Response(stream, { headers: { "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-store", "X-Accel-Buffering": "no" } })
}
