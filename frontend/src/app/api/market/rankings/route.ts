import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { MarketRankings } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /market/rankings（證交所與櫃買中心同一天的收盤行情）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<MarketRankings>("/market/rankings"))
  } catch (err) {
    console.error("[market/rankings route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
