import { cookies } from "next/headers"
import { readSettings } from "@/lib/settings"

export async function getSettings() {
  const store = await cookies()
  return readSettings((name) => store.get(name)?.value)
}
