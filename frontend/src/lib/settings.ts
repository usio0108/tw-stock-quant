// 使用者設定，每項存一個 cookie：伺服器第一次輸出畫面就能套用，不會先閃一下預設值。
// 只存在這個瀏覽器；自選股另存 localStorage（見 watchlist.ts）。

/** 每項的第一個選項就是預設值 */
export const SETTINGS = {
  home: { label: "開啟網站時先看", help: "直接輸入網址首頁時會進到這一頁。",
    options: [["market", "市場總覽"], ["stock", "個股分析"], ["watchlist", "自選股"], ["screening", "每週選股"]] },
  text: { label: "文字大小", help: "「大」會把全站文字和按鈕放大約一成。圖表裡的數字不變。",
    options: [["standard", "標準"], ["large", "大"]] },
  tab: { label: "個股頁先開哪個分頁", help: "從其他頁面指定分頁的連結不受影響。",
    options: [["intraday", "分時"], ["chart", "K 線圖"], ["stats", "速查指標"], ["chip", "籌碼面"], ["profile", "基本面"], ["news", "新聞"]] },
  interval: { label: "K 線預設週期", help: "每根 K 棒代表多久。看波段常用日 K，看長期趨勢用週 K 或月 K。技術訊號會跟著週期改算。",
    options: [["1d", "日"], ["1wk", "週"], ["1mo", "月"], ["60m", "60 分"], ["30m", "30 分"], ["15m", "15 分"], ["5m", "5 分"]] },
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
export function saveSetting(key: SettingKey, value: string) {
  const pair = `setting-${key}=${value}`
  document.cookie = `${pair}; path=/; max-age=34560000; samesite=lax` // 400 天，瀏覽器允許的上限
  return document.cookie.split("; ").includes(pair)
}
