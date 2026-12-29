// 最近看過的股票，存在這個瀏覽器；只是方便，讀寫失敗就當作沒有，不打擾使用者。

export interface RecentStock { ticker: string; name: string }

const STORAGE_KEY = "stock-analysis:recent"
const LIMIT = 8

export function readRecent(): RecentStock[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "[]")
    return Array.isArray(parsed) ? parsed.filter((s) => typeof s?.ticker === "string" && typeof s?.name === "string") : []
  } catch {
    return []
  }
}

export function addRecent(stock: RecentStock) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify([stock, ...readRecent().filter((s) => s.ticker !== stock.ticker)].slice(0, LIMIT)))
  } catch {}
}

export function clearRecent() {
  try {
    window.localStorage.removeItem(STORAGE_KEY)
  } catch {}
}
