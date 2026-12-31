"use server"

import { revalidatePath } from "next/cache"
import { headers } from "next/headers"
import { getAiConfig, listModels, saveAiConfig } from "@/lib/ai-config"
import { aiEnabled } from "@/lib/server-settings"
import { PROVIDERS, isLocal, type AiModel, type ProviderId } from "@/lib/ai-providers"

const PREFERRED = "claude-opus-5-6"

/** 本機或 HTTPS 才算安全；其他連線會把 key 用明文送過網路 */
async function isPrivateConnection() {
  const store = await headers()
  const host = (store.get("host") ?? "").replace(/:\d+$/, "")
  return store.get("x-forwarded-proto") === "https" || ["localhost", "127.0.0.1", "[::1]"].includes(host)
}

/** 驗證 key、讀取模型清單並存起來；input 留空代表用已經存的 key */
export async function connectAi(provider: ProviderId, input: string): Promise<{ models: AiModel[]; model: string } | { error: string }> {
  if (!aiEnabled() || !Object.hasOwn(PROVIDERS, provider)) return { error: "不支援這個供應商" }
  const saved = await getAiConfig(provider)
  const key = String(input).trim() || saved.key
  if (!key && !isLocal(provider)) return { error: "請填入 API key" }
  if (key && !(await isPrivateConnection())) return { error: "這個網址沒有加密，不能儲存 key。請用 http://localhost 或 HTTPS 打開網站" }
  if (key && !/^[\x21-\x7e]{8,300}$/.test(key)) return { error: "這不像 API key，請重新複製" }
  try {
    const models = await listModels(provider, key)
    const model = [saved.model, PREFERRED].find((id) => models.some((item) => item.id === id)) ?? models[0].id
    if (key !== saved.key || model !== saved.model) {
      await saveAiConfig({ provider, key, model })
      revalidatePath("/", "layout")
    }
    return { models, model }
  } catch (error) {
    return { error: (error as Error).message }
  }
}

export async function setAiModel(provider: ProviderId, model: string) {
  if (!Object.hasOwn(PROVIDERS, provider) || !/^[\w.:/@+-]{1,200}$/.test(model)) return
  await saveAiConfig({ ...await getAiConfig(provider), model })
  revalidatePath("/", "layout")
}

export async function disconnectAi(provider: ProviderId) {
  if (!Object.hasOwn(PROVIDERS, provider)) return
  await saveAiConfig({ provider, key: null, model: null })
  revalidatePath("/", "layout")
}
