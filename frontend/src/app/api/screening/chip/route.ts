import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { ChipSignals } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /screening/chip（每天凌晨同步的法人與融資，計算出的籌碼訊號）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<ChipSignals>("/screening/chip"))
  } catch (err) {
    console.error("[screening/chip route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
