import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { Recommendations } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /screening/recommendations（每天凌晨掃描後算好的推薦）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<Recommendations>("/screening/recommendations"))
  } catch (err) {
    console.error("[screening route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
