import { cookies } from "next/headers"
import { parseCards, readSettings } from "@/lib/settings"

export async function getSettings() {
  const store = await cookies()
  return readSettings((name) => store.get(name)?.value)
}

export async function getHomeCards() {
  return parseCards((await cookies()).get("setting-cards")?.value)
}
