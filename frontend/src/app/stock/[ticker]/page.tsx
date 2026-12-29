import { StockAnalysisView } from "@/components/stock-analysis-view"
import { getSettings } from "@/lib/server-settings"

// params is a Promise in Next.js 15+
type Params = Promise<{ ticker: string }>
type SearchParams = Promise<{ tab?: string | string[] }>

export default async function StockPage({ params, searchParams }: { params: Params; searchParams: SearchParams }) {
  const { ticker } = await params
  const { tab } = await searchParams
  const settings = await getSettings()
  return <StockAnalysisView key={ticker} initialTicker={ticker} initialTab={typeof tab === "string" ? tab : settings.tab} initialInterval={settings.interval} />
}
