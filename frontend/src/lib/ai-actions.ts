"use server"

import { revalidatePath } from "next/cache"
import { getAiConfig, listModels, saveAiConfig } from "@/lib/ai-config"
import { aiEnabled } from "@/lib/server-settings"
import { PROVIDERS, isLocal, type AiModel, type ProviderId } from "@/lib/ai-providers"

const PREFERRED = "claude-opus-5-6"

/** 驗證 key、讀取模型清單並存起來；input 留空代表用已經存的 key */
export async function connectAi(provider: ProviderId, input: string): Promise<{ models: AiModel[]; model: string } | { error: string }> {
  if (!aiEnabled() || !Object.hasOwn(PROVIDERS, provider)) return { error: "不支援這個供應商" }
  const saved = await getAiConfig(provider)
  const key = String(input).trim() || saved.key
  if (!key && !isLocal(provider)) return { error: "請填入 API key" }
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
