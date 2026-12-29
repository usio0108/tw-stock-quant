import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { MarketContext } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /market/context（每天凌晨算好的市場環境）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<MarketContext>("/market/context"))
  } catch (err) {
    console.error("[market/context route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
