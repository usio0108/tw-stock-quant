import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { NewsList } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /market/news（中央社財經 RSS）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<NewsList>("/market/news"))
  } catch (err) {
    console.error("[market/news route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "資料來源暫時無法使用" }, { status })
  }
}
