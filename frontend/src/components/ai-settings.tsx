"use client"

import { useEffect, useState, useSyncExternalStore, useTransition } from "react"
import { connectAi, disconnectAi, setAiModel } from "@/app/settings/actions"
import { Select } from "@/components/select"
import { Button } from "@/components/ui/button"
import { PROVIDERS, isLocal, type AiModel, type ProviderId } from "@/lib/ai-providers"

export interface AiStatus { keyHint: string | null; model: string | null; ready: boolean }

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
        {info.help}{info.keyUrl && <>到 <a href={info.keyUrl} target="_blank" rel="noopener noreferrer" className={LINK}>{info.label} 的網站</a>建立 key。key 只存在這個瀏覽器，網頁程式讀不到。用 http:// 從別台電腦連進來時沒有加密，不要在外面的網路使用。</>}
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

export function CliSetup() {
  const origin = useSyncExternalStore(noSubscribe, () => window.location.origin, () => "http://localhost:3000")
  return (
    <div className="space-y-2 px-4 py-3 text-[0.8125rem] leading-normal text-zinc-400">
      <p className="text-sm font-medium text-zinc-100">在你的電腦執行轉接程式</p>
      <p className="text-pretty">使用你電腦上已登入的 Claude Code 或 Codex，用量算在那個帳號。先在專案的 .env 填好 MCP_TOKEN，再到專案資料夾執行，視窗要保持開著：</p>
      <pre className="overflow-x-auto rounded-lg bg-black/40 px-3 py-2.5 text-zinc-200"><code>node scripts/agent-bridge.mjs claude {origin}</code></pre>
      <p className="text-pretty">用 Codex 就把 claude 換成 codex。瀏覽器如果詢問能不能連到這台裝置，請選允許。手機不能用這個方式。</p>
    </div>
  )
}
