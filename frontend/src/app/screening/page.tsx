import { ScreeningView } from "@/components/screening-view"
import { getSettings } from "@/lib/server-settings"

export default async function ScreeningPage() {
  return <ScreeningView minTurnover={Number((await getSettings()).turnover)} />
}
