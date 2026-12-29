import { StockHomeView } from "@/components/stock-home-view"
import { getHomeCards } from "@/lib/server-settings"

export default async function StockHomePage() {
  return <StockHomeView cards={(await getHomeCards()).filter((card) => card.visible).map((card) => card.id)} />
}
