import { POST as handle } from "../route"

export const dynamic = "force-dynamic"

/** 給不能設定標頭的用戶端（ChatGPT）：金鑰放在網址 /mcp/<MCP_TOKEN>，檢查方式和 /mcp 相同 */
export async function POST(request: Request, { params }: { params: Promise<{ key: string }> }) {
  const headers = new Headers(request.headers)
  headers.set("authorization", `Bearer ${(await params).key}`)
  return handle(new Request(request, { headers }))
}
