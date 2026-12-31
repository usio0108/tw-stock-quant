"use client"

import { useEffect, useState, useSyncExternalStore, useTransition } from "react"
import { connectAi, disconnectAi, setAiModel } from "@/lib/ai-actions"
import { Select } from "@/components/select"
import { Button } from "@/components/ui/button"
import { PROVIDERS, isLocal, type AiModel, type ProviderId } from "@/lib/ai-providers"

export interface AiStatus { keyHint: string | null; ready: boolean }

const BUTTON = "h-9 border-zinc-700 px-3.5 max-md:h-11"
const LINK = "text-sky-400 hover:underline"

/** 填 key、選模型。切換供應商時由外層用 key 重新建立 */
export function AiConnection({ provider, status }: { provider: ProviderId; status: AiStatus }) {
  const info: { label: string; help: string; keyUrl?: string } = PROVIDERS[provider]
  const local = isLocal(provider)
  const [models, setModels] = useState<AiModel[] | null>(null)
  const [model, setModel] = useState("")
  const [connected, setConnected] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pending, start] = useTransition()

  function connect(key: string) {
    start(async () => {
      const result = await connectAi(provider, key).catch(() => ({ error: "無法儲存，請再試一次" }))
      if ("error" in result) return setError(result.error)
      setError(null)
      setModels(result.models)
      setModel(result.model)
      setConnected(true)
    })
  }

  // 已經設定過的（或不需要 key 的）直接讀模型清單；切換供應商會重新掛載，只需要跑一次
  useEffect(() => {
    if (local || status.keyHint) connect("")
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function disconnect() {
    start(async () => {
      await disconnectAi(provider)
      setModels(null)
      setConnected(false)
      setError(null)
    })
  }

  return (
    <div className="space-y-3 px-4 py-3">
      <p id="ai-key-help" className="text-pretty text-[0.8125rem] leading-normal text-zinc-400">
        {info.help}{info.keyUrl && <>到 <a href={info.keyUrl} target="_blank" rel="noopener noreferrer" className={LINK}>{info.label} 的網站</a>建立 key。key 只存在這個瀏覽器，網頁程式讀不到。</>}
      </p>
      {!local && (
        <form onSubmit={(event) => { event.preventDefault(); const form = event.currentTarget; connect(String(new FormData(form).get("key") ?? "")); form.reset() }}>
          <label htmlFor="ai-key" className="text-sm font-medium text-zinc-100">
            API key{status.keyHint && <span className="ml-2 text-[0.8125rem] font-normal text-zinc-400">已設定，末四碼 {status.keyHint}</span>}
          </label>
          <div className="mt-1.5 flex gap-2">
            <input id="ai-key" name="key" type="password" required autoComplete="off" spellCheck={false} aria-describedby="ai-key-help" placeholder={status.keyHint ? "貼上新的 key 來更換" : "貼上 key"}
              className="h-9 min-w-0 flex-1 rounded-lg border border-zinc-700 bg-zinc-800 px-3 text-sm text-zinc-100 outline-none placeholder:text-zinc-500 focus-visible:ring-3 focus-visible:ring-ring/50 max-md:h-11" />
            <Button type="submit" variant="outline" className={BUTTON} disabled={pending}>儲存</Button>
            {status.keyHint && <Button type="button" variant="outline" className={BUTTON} disabled={pending} onClick={disconnect}>刪除</Button>}
          </div>
        </form>
      )}
      {connected && models && (
        <div>
          <label htmlFor="ai-model" className="text-sm font-medium text-zinc-100">模型</label>
          <Select id="ai-model" className="mt-1.5" value={model} onChange={(event) => { const id = event.target.value; setModel(id); start(() => setAiModel(provider, id)) }}>
            {models.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
          </Select>
        </div>
      )}
      <div role="status" className="text-sm empty:hidden">
        {pending ? <span className="text-zinc-400">連線中…</span>
          : error ? <span className="text-amber-300">{error}。{local && <button type="button" onClick={() => connect("")} className={LINK}>再試一次</button>}</span>
          : connected && <span className="text-zinc-300">已連上 {info.label}，可以按右下角的「問 AI」了。</span>}
      </div>
    </div>
  )
}

const noSubscribe = () => () => {}

const useOrigin = () => useSyncExternalStore(noSubscribe, () => window.location.origin, () => "http://localhost:3000")
const CODE = "overflow-x-auto rounded-lg bg-black/40 px-3 py-2.5 text-zinc-200"
const MANUAL = "https://github.com/usio0108/tw-stock-quant/blob/main/docs/manual.md#5-在網站外面的-ai-使用"

/** 金鑰不顯示在這裡：設定頁不用登入就能打開 */
export function ExternalSetup() {
  const origin = useOrigin()
  return (
    <div className="space-y-2 px-4 py-3 text-[0.8125rem] leading-normal text-zinc-400">
      <p className="text-pretty">把網站加到你平常用的 AI，直接在那裡查資料。上面的設定不影響這裡。「你的金鑰」是專案 .env 裡的 MCP_TOKEN，等於密碼，不要給別人。</p>
      <p className="pt-1 text-sm font-medium text-zinc-100">Claude Code</p>
      <pre className={CODE}><code>{`claude mcp add --scope user --transport http tw-stock ${origin}/mcp --header "Authorization: Bearer 你的金鑰"`}</code></pre>
      <p className="pt-1 text-sm font-medium text-zinc-100">Codex</p>
      <pre className={CODE}><code>{`codex mcp add tw-stock --url ${origin}/mcp/你的金鑰`}</code></pre>
      <p className="pt-1 text-sm font-medium text-zinc-100">Claude、ChatGPT 的網頁與手機 App</p>
      <p className="text-pretty">它們從雲端連線，要先有公開的 HTTPS 網址。<a href={MANUAL} target="_blank" rel="noopener noreferrer" className={LINK}>看使用手冊的步驟</a></p>
    </div>
  )
}

export function CliSetup() {
  const origin = useOrigin()
  return (
    <div className="space-y-2 px-4 py-3 text-[0.8125rem] leading-normal text-zinc-400">
      <p className="text-sm font-medium text-zinc-100">在你的電腦執行轉接程式</p>
      <p className="text-pretty">使用你電腦上已登入的 Claude Code 或 Codex，用量算在那個帳號。Windows 在專案資料夾雙擊 chat.cmd；其他系統執行下面這行。視窗要保持開著：</p>
      <pre className={CODE}><code>node scripts/agent-bridge.mjs claude {origin}</code></pre>
      <p className="text-pretty">用 Codex 就把 claude 換成 codex。需要 Node.js 22，專案的 .env 也要有 MCP_TOKEN（install.cmd 會自動產生）。瀏覽器如果詢問能不能連到這台裝置，請選允許。手機不能用這個方式。</p>
    </div>
  )
}
