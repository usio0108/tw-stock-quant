import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { MarketOverviewData } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /market/overview（證交所、國發會、Yahoo），各項附自己的資料日期
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<MarketOverviewData>("/market/overview"))
  } catch (err) {
    console.error("[market route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
