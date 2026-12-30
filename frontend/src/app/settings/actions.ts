"use server"

import { revalidatePath } from "next/cache"
import { setAiKey } from "@/lib/ai-key"

/** 回傳錯誤訊息；成功是 null */
export async function saveAiKey(input: string): Promise<string | null> {
  const key = String(input).trim()
  if (!/^sk-ant-[\w-]{20,300}$/.test(key)) return "這不像 Claude API key，開頭應該是 sk-ant-"
  await setAiKey(key)
  revalidatePath("/", "layout")
  return null
}

export async function removeAiKey() {
  await setAiKey(null)
  revalidatePath("/", "layout")
}
