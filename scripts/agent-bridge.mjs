// 讓網頁聊天使用這台電腦上的 Claude Code 或 Codex。不需要安裝套件：
//   node scripts/agent-bridge.mjs [網站網址]
// 網頁用 GET /agents 問這台電腦裝了哪些 CLI，用 POST /chat 指定要用哪一個。Windows 由設定頁的「尋找」按鈕啟動（見 scripts/windows.ps1）。
// 只執行你自己安裝並登入的 CLI，不讀取也不保存任何登入資料。CLI 的內建工具全部關閉，只能用網站 /mcp 的唯讀工具。
// 只接受本機連線，而且只回應指定網站的網頁，其他網站叫不動它。
import { spawn } from "node:child_process"
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import { homedir, tmpdir } from "node:os"
import { delimiter, dirname, join } from "node:path"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"

const PORT = 3939
const MAX_BODY = 1_000_000
const IDLE_MS = 30 * 60_000 // 這麼久沒人用就結束，不常駐
const AGENTS = ["claude", "codex"]
const [site = "http://localhost:3000"] = process.argv.slice(2)
const origin = new URL(site).origin
const envFile = join(dirname(fileURLToPath(import.meta.url)), "..", ".env")
// 每次重讀，換金鑰後不用重新啟動
const readToken = () => process.env.MCP_TOKEN || (existsSync(envFile) && readFileSync(envFile, "utf8").match(/^MCP_TOKEN=["']?([^"'\r\n]+)/m)?.[1])
if (!readToken()) fail("找不到 MCP_TOKEN：請填在專案的 .env，要和網站使用的同一組")

/** 執行檔的完整路徑，沒裝回 undefined。Windows 只認 .exe：npm 裝的是 .cmd，Node 不能直接執行 */
function find(agent) {
  const file = process.platform === "win32" ? `${agent}.exe` : agent
  return [...(process.env.PATH ?? "").split(delimiter), join(homedir(), ".local", "bin")].filter(Boolean).map((folder) => join(folder, file)).find((path) => existsSync(path))
}

function fail(message) {
  console.error(message)
  process.exit(1)
}

// frontend/src/app/api/chat/route.ts 有同樣內容，改的時候一起改
const STYLE = `你是台股分析網站裡的助理，使用者是投資新手。用繁體中文，先講結論再講理由，使用者沒有要求細節時控制在 150 字左右；不熟的名詞用一句白話解釋。
數字一律來自 tw-stock 工具，附上資料日期；查不到就直說。只用簡單的 Markdown：粗體、清單、小表格。不用表情符號。`

const folder = mkdtempSync(join(tmpdir(), "tw-stock-chat-")) // 空資料夾，CLI 讀不到專案的設定檔
const mcpConfig = join(folder, "mcp.json")
// 金鑰用環境變數帶，不寫進檔案
writeFileSync(mcpConfig, JSON.stringify({ mcpServers: { "tw-stock": { type: "http", url: `${origin}/mcp?readonly=1`, headers: { Authorization: "Bearer ${MCP_TOKEN}" } } } }))
process.on("exit", () => rmSync(folder, { recursive: true, force: true }))
process.on("SIGINT", () => process.exit())
process.on("SIGTERM", () => process.exit())

const ARGS = {
  claude: ["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--no-session-persistence", "--setting-sources", "",
    "--tools", "", "--strict-mcp-config", "--mcp-config", mcpConfig, "--allowedTools", "mcp__tw-stock", "--permission-mode", "dontAsk", "--system-prompt", STYLE],
  codex: ["exec", "--json", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "apps", "--disable", "browser_use", "--disable", "computer_use",
    "-c", `mcp_servers.tw-stock.url="${origin}/mcp?readonly=1"`, "-c", 'mcp_servers.tw-stock.bearer_token_env_var="MCP_TOKEN"', "-"],
}

/** 把 CLI 的一行輸出轉成網頁看得懂的事件；不需要的回 null */
function toEvent(line) {
  let data
  try { data = JSON.parse(line) } catch { return null }
  const { event, item } = data
  const tool = (name) => ({ type: "tool", name: name.replace("mcp__tw-stock__", "") })
  if (event?.type === "content_block_delta" && event.delta.type === "text_delta") return { type: "text", text: event.delta.text }
  if (event?.type === "content_block_start" && event.content_block.type === "tool_use") return tool(event.content_block.name)
  if (data.type === "result" && data.is_error) return { type: "error", message: `Claude Code：${String(data.result ?? "執行失敗").slice(0, 300)}` }
  if (data.type === "item.started" && item?.type === "mcp_tool_call") return tool(item.tool)
  if (data.type === "item.completed" && item?.type === "agent_message" && item.phase !== "commentary") return { type: "text", text: `${item.text}\n\n` }
  if (data.type === "turn.failed") return { type: "error", message: `Codex：${String(data.error?.message ?? "執行失敗").slice(0, 300)}` }
  return null
}

function prompt({ messages, page, agent }) {
  const history = messages.slice(0, -1).map(({ role, text }) => `${role === "user" ? "使用者" : "你"}：${text}`).join("\n\n")
  return [agent === "codex" && STYLE, history && `先前的對話：\n${history}`, `使用者正在看的頁面：${page}`, `使用者的問題：${messages.at(-1).text}`].filter(Boolean).join("\n\n")
}

const valid = (body) => AGENTS.includes(body?.agent) && Array.isArray(body?.messages) && body.messages.length > 0 && body.messages.length <= 200 && typeof body.page === "string"
  && body.messages.every((m) => typeof m?.text === "string" && typeof m.role === "string")

function answer(body, request, response) {
  const { agent } = body
  response.writeHead(200, { "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-store" })
  const send = (event) => response.write(`${JSON.stringify(event)}\n`)
  // 使用者的文字只走 stdin，不進命令列
  const child = spawn(find(agent) ?? agent, ARGS[agent], { cwd: folder, env: { ...process.env, MCP_TOKEN: readToken() }, stdio: ["pipe", "pipe", "pipe"], windowsHide: true })
  let sent = false, errors = ""
  createInterface({ input: child.stdout }).on("line", (line) => {
    const event = toEvent(line)
    if (event) { sent = true; send(event) }
  })
  child.stderr.on("data", (chunk) => { errors = (errors + chunk).slice(-1000) })
  child.on("error", (error) => { sent = true; send({ type: "error", message: error.code === "ENOENT" ? `這台電腦找不到 ${agent}，請先安裝並登入。` : `無法執行 ${agent}` }); response.end() })
  child.on("close", (code) => {
    if (response.writableEnded) return
    if (!sent) {
      console.error(errors)
      send({ type: "error", message: `${agent} 沒有回答（代碼 ${code}）。請在終端機執行一次 ${agent}，確認已經登入。` })
    }
    response.end()
  })
  child.stdin.on("error", () => {})
  child.stdin.end(prompt(body))
  response.on("close", () => { if (child.exitCode === null) child.kill() }) // 使用者按了停止
}

const idle = setTimeout(() => process.exit(), IDLE_MS)

createServer((request, response) => {
  const reject = (status, message) => { response.writeHead(status, { "Content-Type": "application/json; charset=utf-8" }).end(JSON.stringify({ error: message })) }
  // Host 擋 DNS rebinding，Origin 擋其他網站
  if (request.headers.host !== `127.0.0.1:${PORT}` || request.headers.origin !== origin) return reject(403, "只接受設定的網站")
  idle.refresh()
  response.setHeader("Access-Control-Allow-Origin", origin)
  response.setHeader("Vary", "Origin")
  if (request.method === "OPTIONS") {
    return response.writeHead(204, { "Access-Control-Allow-Methods": "POST", "Access-Control-Allow-Headers": "content-type", "Access-Control-Allow-Private-Network": "true" }).end()
  }
  if (request.method === "GET" && request.url === "/agents") {
    return response.writeHead(200, { "Content-Type": "application/json", "Cache-Control": "no-store" }).end(JSON.stringify(AGENTS.filter(find)))
  }
  if (request.method !== "POST" || request.url !== "/chat") return reject(404, "沒有這個網址")
  let text = ""
  request.setEncoding("utf8")
  request.on("data", (chunk) => {
    text += chunk
    if (text.length > MAX_BODY) request.destroy()
  })
  request.on("end", () => {
    let body
    try { body = JSON.parse(text) } catch { /* 下面一起回錯 */ }
    if (!valid(body)) return reject(400, "問題格式不正確")
    answer(body, request, response)
  })
}).on("error", (error) => fail(error.code === "EADDRINUSE" ? `${PORT} 已被使用，可能已經有一個在執行` : error.message))
  .listen(PORT, "127.0.0.1", () => console.log(`網頁聊天可以用 ${AGENTS.filter(find).join("、") || "（還沒找到 Claude Code 或 Codex）"}，只回應 ${origin}。30 分鐘沒用會自動結束。`))
