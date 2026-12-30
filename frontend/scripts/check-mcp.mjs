// 對著執行中的網站測 MCP 接口：MCP_TOKEN=... node scripts/check-mcp.mjs [網址]
import assert from "node:assert/strict"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js"

const url = new URL("/mcp", process.argv[2] ?? "http://127.0.0.1:3000")
for (const authorization of [undefined, "Bearer wrong", `Bearer ${process.env.MCP_TOKEN}x`]) {
  const response = await fetch(url, { method: "POST", headers: authorization ? { authorization } : {}, body: "{}" })
  assert.equal(response.status, 401, `${authorization ? "錯的" : "沒帶"}金鑰應該被擋`)
}

const client = new Client({ name: "check", version: "1" })
await client.connect(new StreamableHTTPClientTransport(url, { requestInit: { headers: { authorization: `Bearer ${process.env.MCP_TOKEN}` } } }))
const { tools } = await client.listTools()
assert.equal(tools.length, 11)
assert(tools.every((tool) => tool.annotations?.readOnlyHint))

const call = async (name, args = {}) => {
  const started = Date.now()
  const result = await client.callTool({ name, arguments: args }, undefined, { timeout: 180_000 })
  const { text } = result.content[0]
  console.log(`${name} ${JSON.stringify(args)} ${result.isError ? "錯誤：" + text : text.length + " 字"} ${Date.now() - started}ms`)
  return result.isError ? { error: text } : JSON.parse(text)
}
assert((await call("search_stocks", { query: "台積" })).some((stock) => stock.ticker === "2330"))
assert((await call("get_stock_price", { ticker: "2330" })).latest.price > 0)
assert((await call("get_stock_price", { ticker: "9999" })).error)
assert((await call("get_stock_price", { ticker: "../x" })).error)
const [fundamentals, chip, screening, market, dividends, news, rankings] = await Promise.all([
  call("get_stock_fundamentals", { ticker: "2330" }), call("get_stock_chip", { ticker: "2330" }), call("get_screening", { list: "fundamental" }), call("get_market"),
  call("get_stock_dividends", { ticker: "2330" }), call("get_stock_news", { ticker: "2330" }), call("get_rankings"),
])
assert(fundamentals.valuation && fundamentals.rules.length === 4)
assert(chip.institutional.length > 0)
assert(screening.stocks.length > 0 && screening.stocks.length <= 30)
assert(market.indices && market.overview)
assert(dividends.records.length > 0)
assert(news.announcements && news.news)
assert(rankings.gainers.length > 0)
assert((await call("get_stock_news", { ticker: "9999" })).error)
const rules = await call("check_stock_rules", { ticker: "2330" })
assert(rules.technical.rules.length === 4 && rules.fundamental.rules.length === 4)
assert((await call("check_stock_rules", { ticker: "9999" })).error)
for (const topic of ["overview", "validation", "technical", "fundamental", "market"]) {
  const doc = await client.callTool({ name: "get_strategy", arguments: { topic } })
  assert(!doc.isError && doc.content[0].text.startsWith("# "), topic)
}
await client.close()
console.log("PASS: 金鑰、11 個唯讀工具")
