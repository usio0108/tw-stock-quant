import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { FuturesData } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /market/futures（期交所盤後資料）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<FuturesData>("/market/futures"))
  } catch (err) {
    console.error("[market/futures route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
