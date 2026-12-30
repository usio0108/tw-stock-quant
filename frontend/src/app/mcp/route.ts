import { createHash, timingSafeEqual } from "node:crypto"
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js"
import { createMcpServer } from "@/lib/mcp-server"

export const dynamic = "force-dynamic"

const digest = (text: string) => createHash("sha256").update(text).digest()

export async function POST(request: Request) {
  const token = process.env.MCP_TOKEN
  if (!token) return Response.json({ error: "還沒有設定 MCP_TOKEN，接口未開放" }, { status: 404 })
  if (!timingSafeEqual(digest(request.headers.get("authorization") ?? ""), digest(`Bearer ${token}`))) {
    return Response.json({ error: "金鑰不對" }, { status: 401, headers: { "WWW-Authenticate": "Bearer" } })
  }
  // 無狀態：每次請求各自一組，不留連線
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true })
  await createMcpServer().connect(transport)
  return transport.handleRequest(request)
}
