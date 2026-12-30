import "server-only"
import { createGoogle } from "@ai-sdk/google"
import { createOpenAI } from "@ai-sdk/openai"
import { createOpenAICompatible } from "@ai-sdk/openai-compatible"
import type { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { APICallError, RetryError, dynamicTool, isStepCount, jsonSchema, streamText, type JSONSchema7 } from "ai"
import { BASE_URLS, type AiConfig } from "@/lib/ai-config"
import { PROVIDERS, isLocal } from "@/lib/ai-providers"
import type { ChatEvent, ChatMessage } from "@/lib/chat"

/** Claude 以外的供應商。各家查資料的格式不同，由 AI SDK 處理 */
function createModel({ provider, key, model }: AiConfig) {
  if (provider === "openai") return createOpenAI({ apiKey: key! })(model!)
  if (provider === "gemini") return createGoogle({ apiKey: key! })(model!)
  return createOpenAICompatible({ name: provider, baseURL: BASE_URLS[provider as keyof typeof BASE_URLS], apiKey: key ?? undefined })(model!)
}

export async function* askOther(config: AiConfig, { client, system, messages, maxRounds, signal }: {
  client: Client; system: string; messages: ChatMessage[]; maxRounds: number; signal: AbortSignal
}): AsyncGenerator<ChatEvent> {
  const { tools } = await client.listTools()
  const result = streamText({
    model: createModel(config), instructions: system, abortSignal: signal, stopWhen: isStepCount(maxRounds),
    messages: messages.map(({ role, text }) => ({ role, content: text })),
    tools: Object.fromEntries(tools.map(({ name, description, inputSchema }) => [name, dynamicTool({
      description, inputSchema: jsonSchema(inputSchema as JSONSchema7),
      execute: async (input) => {
        const { content, isError } = await client.callTool({ name, arguments: input as Record<string, unknown> })
        const text = (content as { text?: string }[]).map((part) => part.text ?? "").join("\n")
        return isError ? `查詢失敗：${text}` : text
      },
    })])),
    onError: () => {}, // 錯誤從下面的串流處理
  })
  let finish = ""
  for await (const part of result.fullStream) {
    if (part.type === "text-delta") yield { type: "text", text: part.text }
    else if (part.type === "tool-call") yield { type: "tool", name: part.toolName }
    else if (part.type === "error") throw part.error
    else if (part.type === "finish") finish = part.finishReason
  }
  if (finish === "content-filter") yield { type: "error", message: "AI 拒絕回答這個問題，換個問法試試。" }
  else if (finish !== "stop") yield { type: "error", message: "回答太長或查了太多輪，先停在這裡。可以把問題拆小一點再問。" }
}

export function otherErrorMessage(error: unknown, provider: AiConfig["provider"]): string {
  const cause = RetryError.isInstance(error) ? error.lastError : error
  const { label } = PROVIDERS[provider]
  const status = APICallError.isInstance(cause) ? cause.statusCode : undefined
  if (status === 401 || status === 403) return `${label} 的 key 不正確，或沒有權限，請到設定重新填寫。`
  if (status === 402 || status === 429) return `${label} 的餘額不足或用量達到上限。`
  if (status === 404) return "找不到選擇的模型，請到設定換一個。"
  if (status === 400) return "這個模型沒有接受請求，可能不支援查資料（tools），請到設定換一個。"
  if (APICallError.isInstance(cause) && status === undefined) return isLocal(provider) ? `連不到 ${label}，請確認它已經啟動。` : `連不到 ${label}，請檢查網路。`
  return "回答時發生錯誤，請再試一次。"
}
