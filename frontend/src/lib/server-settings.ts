import { cookies } from "next/headers"
import { parseCards, readSettings } from "@/lib/settings"

/** 網頁聊天；.env 設 AI_CHAT=off 整個關閉。每個瀏覽器還是要自己到設定裡打開 */
export const aiEnabled = () => process.env.AI_CHAT !== "off"

export async function getSettings() {
  const store = await cookies()
  const settings = readSettings((name) => store.get(name)?.value)
  return aiEnabled() ? settings : { ...settings, ai: "off" as const }
}

export async function getHomeCards() {
  return parseCards((await cookies()).get("setting-cards")?.value)
}
