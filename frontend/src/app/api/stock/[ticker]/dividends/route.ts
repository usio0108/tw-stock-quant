import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { DividendHistory } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /stocks/{ticker}/dividends（FinMind 實際配發＋交易所已決議方案）
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ ticker: string }> }
) {
  const { ticker } = await params
  try {
    const data = await fetchFromDataService<DividendHistory>(`/stocks/${ticker}/dividends`)
    return Response.json(data)
  } catch (err) {
    console.error("[stock/dividends route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "Failed to fetch dividends" }, { status })
  }
}
