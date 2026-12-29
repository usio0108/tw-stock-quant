import { StockAnalysisView } from "@/components/stock-analysis-view"

// params is a Promise in Next.js 15+
type Params = Promise<{ ticker: string }>
type SearchParams = Promise<{ tab?: string | string[] }>

export default async function StockPage({ params, searchParams }: { params: Params; searchParams: SearchParams }) {
  const { ticker } = await params
  const { tab } = await searchParams
  return <StockAnalysisView key={ticker} initialTicker={ticker} initialTab={typeof tab === "string" ? tab : undefined} />
}
