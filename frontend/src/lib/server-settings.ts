import { cookies } from "next/headers"
import { parseCards, readSettings } from "@/lib/settings"

/** 網頁聊天預設關閉，.env 設 AI_CHAT=on 才開放 */
export const aiEnabled = () => process.env.AI_CHAT === "on"

export async function getSettings() {
  const store = await cookies()
  const settings = readSettings((name) => store.get(name)?.value)
  return aiEnabled() ? settings : { ...settings, ai: "off" as const }
}

export async function getHomeCards() {
  return parseCards((await cookies()).get("setting-cards")?.value)
}
