import "server-only"
import Anthropic from "@anthropic-ai/sdk"
import { cookies } from "next/headers"
import { PROVIDERS, isLocal, type AiModel, type ProviderId } from "@/lib/ai-providers"

// key 與模型只放在使用者自己瀏覽器的 httpOnly cookie，每家各一份：網頁程式讀不到，伺服器用完就忘，不進資料庫。
const COOKIE = { httpOnly: true, sameSite: "strict", path: "/", maxAge: 34_560_000 } as const

export interface AiConfig { provider: ProviderId; key: string | null; model: string | null }

export async function getAiConfig(provider: ProviderId): Promise<AiConfig> {
  const store = await cookies()
  return { provider, key: store.get(`ai-key-${provider}`)?.value ?? null, model: store.get(`ai-model-${provider}`)?.value ?? null }
}

/** 每家的狀態，給畫面用，不含完整的 key */
export async function getAiStatuses() {
  const entries = await Promise.all((Object.keys(PROVIDERS) as ProviderId[]).map(async (provider) => {
    const { key, model } = await getAiConfig(provider)
    return [provider, { keyHint: key?.slice(-4) ?? null, ready: Boolean(model && (key || isLocal(provider))) }] as const
  }))
  return Object.fromEntries(entries) as Record<ProviderId, { keyHint: string | null; ready: boolean }>
}

export async function saveAiConfig({ provider, key, model }: AiConfig) {
  const store = await cookies()
  for (const [name, value] of [[`ai-key-${provider}`, key], [`ai-model-${provider}`, model]] as const) {
    if (value) store.set(name, value, COOKIE)
    else store.delete(name)
  }
}

/** 本機模型在使用者的電腦上；網站跑在 Docker 時由 LOCAL_AI_HOST 指到宿主機 */
const LOCAL_HOST = process.env.LOCAL_AI_HOST || "127.0.0.1"
export const BASE_URLS: Record<Exclude<ProviderId, "claude">, string> = {
  openai: "https://api.openai.com/v1",
  gemini: "https://generativelanguage.googleapis.com/v1beta/openai",
  grok: "https://api.x.ai/v1",
  deepseek: "https://api.deepseek.com",
  openrouter: "https://openrouter.ai/api/v1",
  ollama: `http://${LOCAL_HOST}:11434/v1`,
  lmstudio: `http://${LOCAL_HOST}:1234/v1`,
}

// 清單裡混著語音、圖片等不能聊天的模型
const NOT_CHAT = /embed|tts|whisper|audio|image|imagen|veo|lyria|realtime|live|moderation|transcri|translate|dall-e|sora|instruct|babbage|davinci|aqa|robotics|computer-use/i

/** 直接問供應商現在有哪些模型，順便確認 key 能用。失敗時丟出可以顯示的原因 */
export async function listModels(provider: ProviderId, key: string | null): Promise<AiModel[]> {
  const { label } = PROVIDERS[provider]
  if (provider === "claude") {
    try {
      const page = await new Anthropic({ apiKey: key!, timeout: 10_000, maxRetries: 0 }).models.list({ limit: 100 })
      return page.data.map((model) => ({ id: model.id, label: model.display_name }))
    } catch (error) {
      throw new Error(error instanceof Anthropic.AuthenticationError ? "key 不正確或已停用" : `暫時連不到 ${label}，請稍後再試`)
    }
  }
  const get = (path: string) => fetch(`${BASE_URLS[provider]}${path}`, {
    headers: key ? { Authorization: `Bearer ${key}` } : {}, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10_000),
  }).catch(() => null)
  let response = provider === "openrouter" ? await get("/key") : null // 它的模型清單是公開的，要另外驗證 key
  if (provider !== "openrouter" || response?.ok) response = await get("/models")
  if (!response) throw new Error(isLocal(provider) ? `連不到 ${label}，請確認它已經啟動` : `暫時連不到 ${label}，請稍後再試`)
  if ([400, 401, 403].includes(response.status)) throw new Error("key 不正確，或沒有權限")
  if (!response.ok) throw new Error(`${label} 暫時無法使用（${response.status}）`)
  const { data } = await response.json() as { data?: { id: string; name?: string; created?: number; supported_parameters?: string[] }[] }
  const models = (data ?? [])
    .filter((model) => !NOT_CHAT.test(model.id) && (!model.supported_parameters || model.supported_parameters.includes("tools")))
    .sort((a, b) => (b.created ?? 0) - (a.created ?? 0))
    .map((model) => ({ id: model.id.replace(/^models\//, ""), label: model.name ?? model.id.replace(/^models\//, "") }))
  if (!models.length) throw new Error(isLocal(provider) ? `${label} 裡還沒有模型，請先下載一個` : "這把 key 沒有可以用的聊天模型")
  return models
}
