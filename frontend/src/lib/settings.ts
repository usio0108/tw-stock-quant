import { PROVIDERS, type ProviderId } from "@/lib/ai-providers"

// 使用者設定，每項存一個 cookie：伺服器第一次輸出畫面就能套用，不會先閃一下預設值。
// 只存在這個瀏覽器；自選股另存 localStorage（見 watchlist.ts）。

/** 每項的第一個選項就是預設值 */
export const SETTINGS = {
  home: { label: "首頁", help: "打開網站時先看到的頁面。",
    options: [["market", "市場總覽"], ["stock", "個股分析"], ["watchlist", "自選股"], ["screening", "每週選股"]] },
  text: { label: "文字大小", help: "放大全站文字與按鈕，圖表內的數字不變。",
    options: [["standard", "標準"], ["large", "大"]] },
  tab: { label: "預設分頁", help: "打開個股時先看到的分頁。",
    options: [["overview", "總覽"], ["chart", "K 線圖"], ["stats", "速查指標"], ["chip", "籌碼面"], ["profile", "基本面"], ["news", "新聞"]] },
  interval: { label: "K 線週期", help: "看波段常用日 K，看長期趨勢用週 K 或月 K。",
    options: [["1d", "日 K"], ["1wk", "週 K"], ["1mo", "月 K"], ["60m", "60 分"], ["30m", "30 分"], ["15m", "15 分"], ["5m", "5 分"]] },
  turnover: { label: "最低成交值", help: "太冷門的股票不容易買賣。選股頁會先套用，也能臨時改。",
    options: [["0", "不限"], ["10000000", "1 千萬以上"], ["50000000", "5 千萬以上"], ["100000000", "1 億以上"]] },
  ai: { label: "用什麼回答", help: "打開後，每一頁右下角會出現聊天按鈕，可以直接問股票與選股策略。",
    options: [["off", "關閉"], ["api", "API／本機模型"], ["cli", "本機 CLI"]] },
  cli: { label: "本機 CLI", help: "在這台電腦找到的 CLI，用量算在它登入的帳號。",
    options: [["claude", "Claude Code"], ["codex", "Codex"]] },
  provider: { label: "供應商", help: "雲端模型要自己的 API key；本機模型免費，但通常比較慢、也比較不準。",
    options: Object.entries(PROVIDERS).map(([id, { label }]) => [id, label] as const) as readonly (readonly [ProviderId, string])[] },
} as const

export type SettingKey = keyof typeof SETTINGS
export type Settings = { [K in SettingKey]: (typeof SETTINGS)[K]["options"][number][0] }

export const SETTING_KEYS = Object.keys(SETTINGS) as SettingKey[]
export const DEFAULT_SETTINGS = readSettings(() => undefined)

/** cookie 可被任意改寫，不在選項內的值一律當成預設 */
export function readSettings(get: (cookie: string) => string | undefined): Settings {
  return Object.fromEntries(SETTING_KEYS.map((key) => {
    const values = SETTINGS[key].options.map(([value]) => value as string)
    const saved = get(`setting-${key}`)
    return [key, saved && values.includes(saved) ? saved : values[0]]
  })) as Settings
}

/** 回傳是否真的存進去（瀏覽器可能封鎖 cookie） */
export function saveSetting(key: SettingKey | "cards", value: string) {
  const pair = `setting-${key}=${value}`
  try {
    document.cookie = `${pair}; path=/; max-age=34560000; samesite=lax` // 400 天，瀏覽器允許的上限
    return document.cookie.split("; ").includes(pair)
  } catch {
    return false // 有些環境一碰 cookie 就丟例外
  }
}

/** 個股分析首頁的卡片，這裡的順序就是預設順序 */
export const HOME_CARDS = {
  watchlist: "自選股", volume: "成交值排行", movers: "漲跌幅排行", streaks: "法人連買", picks: "今日選股", margin: "融資大增",
} as const

export type HomeCard = keyof typeof HOME_CARDS
export interface CardChoice { id: HomeCard; visible: boolean }

/** 存成「watchlist.-volume.movers」，減號代表隱藏。認不得或重複的略過；沒寫到的（日後新增的卡片）排在最後並顯示 */
export function parseCards(saved = ""): CardChoice[] {
  const all = Object.keys(HOME_CARDS) as HomeCard[]
  const chosen = new Map<HomeCard, boolean>()
  for (const item of saved.split(".")) {
    const id = all.find((card) => card === item.replace(/^-/, ""))
    if (id && !chosen.has(id)) chosen.set(id, !item.startsWith("-"))
  }
  for (const id of all) if (!chosen.has(id)) chosen.set(id, true)
  return Array.from(chosen, ([id, visible]) => ({ id, visible }))
}

export function formatCards(cards: CardChoice[]) {
  return cards.map(({ id, visible }) => (visible ? id : `-${id}`)).join(".")
}
