import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { FundamentalScan } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /screening/fundamental（每天凌晨全市場基本面掃描存下的結果）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<FundamentalScan>("/screening/fundamental"))
  } catch (err) {
    console.error("[screening/fundamental route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
