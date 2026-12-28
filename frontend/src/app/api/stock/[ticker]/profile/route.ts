import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { StockProfile } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料（中台 /stocks/{ticker}/profile）：估值與股數來自交易所，52 週高低來自 Fugle，
// EPS 與分析師目標價來自 yfinance；月營收改由 fundamentals 研究入口取得。
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ ticker: string }> }
) {
  const { ticker } = await params
  try {
    const data = await fetchFromDataService<StockProfile>(`/stocks/${ticker}/profile`)
    return Response.json(data)
  } catch (err) {
    console.error("[stock/profile route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "Failed to fetch stock profile" }, { status })
  }
}
