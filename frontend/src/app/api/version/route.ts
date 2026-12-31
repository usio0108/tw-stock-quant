import { fetchFromDataService } from "@/lib/data-service-client"
import type { VersionStatus } from "@/lib/types"

export const dynamic = "force-dynamic"

// 真實資料：中台 /version（比對 GitHub 上的版本號）
export async function GET() {
  try {
    return Response.json(await fetchFromDataService<VersionStatus>("/version"))
  } catch (err) {
    console.error("[version route] error:", err)
    return Response.json({ error: "暫時無法檢查新版" }, { status: 503 })
  }
}
