import type { Metadata } from "next"
import { SettingsView } from "@/components/settings-view"
import { getAiStatus } from "@/lib/ai-config"
import { getHomeCards, getSettings } from "@/lib/server-settings"

export const metadata: Metadata = { title: "設定｜台股分析" }

export default async function SettingsPage() {
  const settings = await getSettings()
  return <SettingsView initial={settings} initialCards={await getHomeCards()} ai={await getAiStatus(settings.provider)} />
}
