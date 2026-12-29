import type { Metadata } from "next"
import { SettingsView } from "@/components/settings-view"
import { getHomeCards, getSettings } from "@/lib/server-settings"

export const metadata: Metadata = { title: "設定｜台股分析" }

export default async function SettingsPage() {
  return <SettingsView initial={await getSettings()} initialCards={await getHomeCards()} />
}
