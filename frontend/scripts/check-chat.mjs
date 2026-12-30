// 測網頁聊天，不花錢：用假的 Claude 與假的 Ollama（11434 不能有真的在跑）。先啟動網站並設 AI_CHAT=on、ANTHROPIC_BASE_URL=http://127.0.0.1:3190，再執行
//   node scripts/check-chat.mjs [網址]
import assert from "node:assert/strict"
import { createServer } from "node:http"

const url = new URL("/api/chat", process.argv[2] ?? "http://127.0.0.1:3000")
const seen = []
let failWith = 0
const fake = createServer((request, response) => {
  let body = ""
  request.on("data", (chunk) => { body += chunk })
  request.on("end", () => {
    if (failWith) return response.writeHead(failWith, { "content-type": "application/json" }).end(JSON.stringify({ type: "error", error: { type: "x", message: "secret detail" } }))
    seen.push({ key: request.headers.authorization, body: JSON.parse(body) })
    const tool = seen.length === 1
    const block = tool ? { type: "tool_use", id: "toolu_1", name: "get_strategy", input: {} } : { type: "text", text: "" }
    const delta = tool ? { type: "input_json_delta", partial_json: "{\"topic\":\"market\"}" } : { type: "text_delta", text: "**結論**" }
    response.writeHead(200, { "content-type": "text/event-stream" })
    for (const event of [
      { type: "message_start", message: { id: "msg_1", type: "message", role: "assistant", model: "x", content: [], stop_reason: null, stop_sequence: null, usage: { input_tokens: 1, output_tokens: 1 } } },
      { type: "content_block_start", index: 0, content_block: block }, { type: "content_block_delta", index: 0, delta }, { type: "content_block_stop", index: 0 },
      { type: "message_delta", delta: { stop_reason: tool ? "tool_use" : "end_turn", stop_sequence: null }, usage: { output_tokens: 1 } }, { type: "message_stop" },
    ]) response.write(`event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`)
    response.end()
  })
}).listen(3190, "127.0.0.1")

const cookie = "setting-ai=api; setting-provider=claude; ai-model-claude=claude-sonnet-5-6; ai-key-claude=sk-ant-test-key"
const ask = (body, headers = { cookie }) => fetch(url, { method: "POST", headers: { "content-type": "application/json", ...headers }, body: JSON.stringify(body) })
const question = { messages: [{ role: "user", text: "舊問題" }, { role: "assistant", text: "舊回答" }, { role: "user", text: "市場環境怎麼判斷？" }], page: "/market" }

assert.equal((await ask(question, {})).status, 401, "沒有 key 要擋")
assert.equal((await ask(question, { cookie: "ai-model-claude=x; ai-key-claude=sk-ant-test-key" })).status, 401, "沒打開 AI 聊天要擋")
for (const bad of [{}, { messages: [], page: "/" }, { messages: [{ role: "system", text: "x" }], page: "/" }, { messages: [{ role: "assistant", text: "x" }], page: "/" }]) {
  assert.equal((await ask(bad)).status, 400)
}

const events = (await (await ask(question)).text()).trim().split("\n").map((line) => JSON.parse(line))
assert.deepEqual(events, [{ type: "tool", name: "get_strategy" }, { type: "text", text: "**結論**" }])
assert.equal(seen[0].key, "Bearer sk-ant-test-key")
assert.equal(seen[0].body.model, "claude-sonnet-5-6")
assert.equal(seen[0].body.tools.length, 11)
assert.equal(seen[0].body.messages.length, 3)
assert(seen[0].body.messages.at(-1).content.includes("/market"))
assert(JSON.stringify(seen[1].body.messages.at(-1)).includes("市場環境"), "工具結果要送回去")

failWith = 401
const denied = await (await ask(question)).text()
assert(denied.includes("API key 不正確") && !denied.includes("secret detail"))

// Claude 以外的供應商走 AI SDK；用 Ollama 的格式測
const local = []
const ollama = createServer((request, response) => {
  let body = ""
  request.on("data", (chunk) => { body += chunk })
  request.on("end", () => {
    if (failWith) return response.writeHead(failWith).end("secret detail")
    local.push(JSON.parse(body))
    const tool = local.length === 1
    const delta = tool ? { role: "assistant", tool_calls: [{ index: 0, id: "call_1", type: "function", function: { name: "get_strategy", arguments: "{\"topic\":\"market\"}" } }] } : { role: "assistant", content: "本機回答" }
    response.writeHead(200, { "content-type": "text/event-stream" })
    for (const choice of [{ index: 0, delta, finish_reason: null }, { index: 0, delta: {}, finish_reason: tool ? "tool_calls" : "stop" }]) {
      response.write(`data: ${JSON.stringify({ id: "x", object: "chat.completion.chunk", created: 1, model: "m", choices: [choice] })}\n\n`)
    }
    response.end("data: [DONE]\n\n")
  })
}).listen(11434, "127.0.0.1")
const localCookie = { cookie: "setting-ai=api; setting-provider=ollama; ai-model-ollama=qwen:8b" }
assert.equal((await ask(question, { cookie: "setting-ai=api; setting-provider=openai; ai-model-openai=x" })).status, 401, "雲端供應商沒有 key 要擋")
failWith = 0
const localEvents = (await (await ask(question, localCookie)).text()).trim().split("\n").map((line) => JSON.parse(line))
assert.deepEqual(localEvents, [{ type: "tool", name: "get_strategy" }, { type: "text", text: "本機回答" }])
assert.equal(local[0].model, "qwen:8b")
assert.equal(local[0].tools.length, 11)
assert(JSON.stringify(local[1].messages.at(-1)).includes("市場環境"), "工具結果要送回去")
failWith = 400
const refused = await (await ask(question, localCookie)).text()
assert(refused.includes("tools") && !refused.includes("secret detail"))
ollama.close()
ollama.closeAllConnections()
assert((await (await ask(question, localCookie)).text()).includes("確認它已經啟動"))
fake.close()
fake.closeAllConnections()
console.log("PASS: 金鑰、格式檢查、Claude 與本機模型查資料後回答、錯誤訊息")
