// 對著執行中的網站測 MCP 接口：MCP_TOKEN=... node scripts/check-mcp.mjs [網址]
import assert from "node:assert/strict"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js"

const url = new URL("/mcp", process.argv[2] ?? "http://127.0.0.1:3000")
for (const authorization of [undefined, "Bearer wrong", `Bearer ${process.env.MCP_TOKEN}x`]) {
  const response = await fetch(url, { method: "POST", headers: authorization ? { authorization } : {}, body: "{}" })
  assert.equal(response.status, 401, `${authorization ? "錯的" : "沒帶"}金鑰應該被擋`)
}

assert.equal((await fetch(new URL("/mcp/wrong", url), { method: "POST", body: "{}" })).status, 401, "網址裡的錯金鑰應該被擋")

const connect = async (target, authorization = `Bearer ${process.env.MCP_TOKEN}`) => {
  const opened = new Client({ name: "check", version: "1" })
  await opened.connect(new StreamableHTTPClientTransport(target, { requestInit: { headers: authorization ? { authorization } : {} } }))
  return opened
}
const readonly = await connect(new URL("?readonly=1", url))
const { tools: safe } = await readonly.listTools()
assert.equal(safe.length, 12)
assert(safe.every((tool) => tool.annotations?.readOnlyHint))
await readonly.close()
const byUrl = await connect(new URL(`/mcp/${process.env.MCP_TOKEN}`, url), null)
assert.equal((await byUrl.listTools()).tools.length, 18)
assert(!(await byUrl.callTool({ name: "get_strategy", arguments: {} })).isError)
await byUrl.close()
const client = await connect(url)
const { tools } = await client.listTools()
assert.equal(tools.length, 18)
assert.deepEqual(tools.filter((tool) => !tool.annotations?.readOnlyHint).map((tool) => tool.name).sort(), ["cancel_paper_order", "close_paper_account", "open_paper_account", "submit_paper_decision"])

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
const advice = await call("get_recommendations")
assert(advice.as_of && Array.isArray(advice.buys) && Array.isArray(advice.sells))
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
// 只測拒絕，不會在正式帳本留下紀錄
const { accounts } = await call("get_paper_account")
assert(Array.isArray(accounts))
for (const account of accounts) assert.equal((await call("get_paper_account", { account_id: account.account_id })).name, account.name)
const watch = await call("get_paper_watch", { tickers: ["2330"] })
assert(watch.index.last > 0 && watch.stocks[0].limit_up > watch.stocks[0].limit_down)
const nobody = [999999, ...accounts.filter((account) => !account.can_operate).map((account) => account.account_id)]
for (const account_id of nobody) assert.match((await call("submit_paper_decision", { account_id, request_key: "check", summary: "檢查" })).error, /AI 帳戶/)
for (const account_id of nobody) assert.match((await call("close_paper_account", { account_id, name: "檢查" })).error, /AI 帳戶/)
assert.match((await call("cancel_paper_order", { order_id: 999999999 })).error, /沒有這筆委託/)
await client.close()
console.log("PASS: 金鑰、14 個唯讀工具、4 個模擬交易寫入工具")
