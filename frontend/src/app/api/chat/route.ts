import Anthropic from "@anthropic-ai/sdk"
import { mcpTools, type MCPClientLike } from "@anthropic-ai/sdk/helpers/beta/mcp"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { InMemoryTransport } from "@modelcontextprotocol/sdk/inMemory.js"
import { getAiKey } from "@/lib/ai-key"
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

export async function POST(request: Request) {
  const [key, { ai, model }, body] = [await getAiKey(), await getSettings(), parseChatRequest(await request.json().catch(() => null))]
  if (ai !== "api" || !key) return Response.json({ error: "還沒有設定 API key" }, { status: 401 })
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
        const { tools } = await client.listTools()
        const messages = body.messages.map(({ role, text }) => ({ role, content: text }))
        messages[messages.length - 1].content += `\n\n（使用者正在看的頁面：${body.page}）`
        const runner = new Anthropic({ apiKey: key }).beta.messages.toolRunner({
          model, max_tokens: 16_000, stream: true, max_iterations: MAX_ROUNDS,
          output_config: { effort: "medium" },
          cache_control: { type: "ephemeral" },
          // 被安全機制誤擋時自動換模型重答；Haiku 沒有這個功能
          ...(model !== "claude-haiku-5-5" && { betas: ["server-side-fallback-2026-07-01" as const], fallbacks: "default" as const }),
          system: `${STYLE}\n\n${client.getInstructions()}`,
          tools: mcpTools(tools, client as MCPClientLike),
          messages,
        }, { signal })
        let stop: string | null = null
        for await (const round of runner) {
          for await (const event of round) {
            if (event.type === "content_block_start" && event.content_block.type === "tool_use") send({ type: "tool", name: event.content_block.name })
            else if (event.type === "content_block_delta" && event.delta.type === "text_delta") send({ type: "text", text: event.delta.text })
          }
          stop = (await round.finalMessage()).stop_reason
        }
        if (stop === "refusal") send({ type: "error", message: "Claude 拒絕回答這個問題，換個問法試試。" })
        else if (stop !== "end_turn") send({ type: "error", message: "回答太長或查了太多輪，先停在這裡。可以把問題拆小一點再問。" })
      } catch (error) {
        if (!signal.aborted) {
          console.error("[chat]", error instanceof Error ? error.message : error)
          send({ type: "error", message: errorMessage(error) })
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
