import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { StockChipData } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /stocks/{ticker}/chip（FinMind、集保結算所）
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ ticker: string }> }
) {
  const { ticker } = await params
  try {
    return Response.json(await fetchFromDataService<StockChipData>(`/stocks/${ticker}/chip`))
  } catch (err) {
    console.error("[stock/[ticker]/chip route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
