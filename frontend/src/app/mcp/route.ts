import { createHash, timingSafeEqual } from "node:crypto"
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js"
import { createMcpServer } from "@/lib/mcp-server"

export const dynamic = "force-dynamic"

const MIN_TOKEN = 32 // 金鑰夠長就猜不出來；不用「錯幾次就鎖住」，否則外人能故意把你鎖在外面

const digest = (text: string) => createHash("sha256").update(text).digest()

export async function POST(request: Request) {
  const token = process.env.MCP_TOKEN
  if (!token) return Response.json({ error: "還沒有設定 MCP_TOKEN，接口未開放" }, { status: 404 })
  if (token.length < MIN_TOKEN) return Response.json({ error: `MCP_TOKEN 太短，至少要 ${MIN_TOKEN} 個字元（用 openssl rand -hex 32 產生）` }, { status: 503 })
  if (!timingSafeEqual(digest(request.headers.get("authorization") ?? ""), digest(`Bearer ${token}`))) {
    return Response.json({ error: "金鑰不對" }, { status: 401, headers: { "WWW-Authenticate": "Bearer" } })
  }
  // 網頁聊天的本機 CLI（scripts/agent-bridge.mjs）用 ?readonly=1，拿不到模擬交易工具
  const paper = new URL(request.url).searchParams.get("readonly") !== "1"
  // 無狀態：每次請求各自一組，不留連線
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true })
  await createMcpServer({ paper }).connect(transport)
  return transport.handleRequest(request)
}
