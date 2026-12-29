import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import type { AnnouncementHistory } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /stocks/{ticker}/announcements（公開資訊觀測站重大訊息，每日同步到資料庫）
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ ticker: string }> }
) {
  const { ticker } = await params
  try {
    const data = await fetchFromDataService<AnnouncementHistory>(`/stocks/${ticker}/announcements`)
    return Response.json(data)
  } catch (err) {
    console.error("[stock/announcements route] error:", err)
    const status = err instanceof DataServiceError ? err.status : 500
    return Response.json({ error: "Failed to fetch announcements" }, { status })
  }
}
