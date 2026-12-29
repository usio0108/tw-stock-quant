import { NextRequest } from "next/server"
import { runPythonModule } from "@/lib/run-python"
import type { StockData } from "@/lib/types"

export const dynamic = "force-dynamic"

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ ticker: string }> }
) {
  const { ticker } = await params
  // 名稱或亂打的字不送進計算層，直接說找不到
  if (!/^[0-9A-Z]{4,8}$/i.test(ticker)) {
    return Response.json({ error: `找不到股票代碼「${ticker}」，可以用名稱搜尋` }, { status: 404 })
  }
  const period = request.nextUrl.searchParams.get("period") ?? "6mo"
  const interval = request.nextUrl.searchParams.get("interval") ?? "1d"

  try {
    const data = await runPythonModule<StockData | { error: string; stale_adjust?: boolean }>("get_stock_data", [ticker, period, interval])
    if ("error" in data) {
      return Response.json(data, { status: data.stale_adjust ? 503 : 404 })
    }
    return Response.json(data)
  } catch (err) {
    console.error("[stock route] error:", err)
    return Response.json({ error: "暫時無法載入股價資料，請稍後再試" }, { status: 500 })
  }
}
