// 網頁聊天可用的 AI 供應商。網址寫死不開放自訂：伺服器會連過去，開放就等於讓人指使它連內部網路。
// 其他家的模型可以透過 OpenRouter 使用。

interface Provider { label: string; local?: true; keyUrl?: string; help: string }

export const PROVIDERS = {
  claude: { label: "Claude", keyUrl: "https://platform.claude.com/settings/keys", help: "按用量付費，和 Claude 訂閱分開計算。" },
  openai: { label: "OpenAI", keyUrl: "https://platform.openai.com/api-keys", help: "按用量付費，和 ChatGPT 訂閱分開計算。" },
  gemini: { label: "Google Gemini", keyUrl: "https://aistudio.google.com/apikey", help: "費用與免費額度依 Google 的規定。" },
  grok: { label: "Grok（xAI）", keyUrl: "https://console.x.ai", help: "按用量付費，和 X、SuperGrok 訂閱分開計算。" },
  deepseek: { label: "DeepSeek", keyUrl: "https://platform.deepseek.com/api_keys", help: "按用量付費。" },
  openrouter: { label: "OpenRouter", keyUrl: "https://openrouter.ai/settings/keys", help: "一把 key 可以用很多家的模型，按用量付費。" },
  ollama: { label: "Ollama（本機）", local: true, help: "免費，資料不會離開電腦。要選支援 tools 的模型，並把環境變數 OLLAMA_CONTEXT_LENGTH 設成 32768 以上，太小會讀不完資料。" },
  lmstudio: { label: "LM Studio（本機）", local: true, help: "免費，資料不會離開電腦。先在 LM Studio 開啟 Local Server，選支援 tool use 的模型，Context Length 設 32768 以上。" },
} as const satisfies Record<string, Provider>

export type ProviderId = keyof typeof PROVIDERS
export interface AiModel { id: string; label: string }
export const isLocal = (id: ProviderId) => "local" in PROVIDERS[id]
