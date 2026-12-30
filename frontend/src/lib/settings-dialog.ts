import { useSyncExternalStore } from "react"

export type SettingsTab = "general" | "stock" | "ai" | "watchlist"

// 設定是蓋在目前頁面上的視窗，側欄、聊天與各頁的文字連結都會打開它，所以狀態放在元件外面
let current: SettingsTab | null = null
const listeners = new Set<() => void>()

/** null 是關閉 */
export function openSettings(tab: SettingsTab | null = "general") {
  current = tab
  listeners.forEach((notify) => notify())
}

function subscribe(notify: () => void) {
  listeners.add(notify)
  return () => { listeners.delete(notify) }
}

export const useSettingsTab = () => useSyncExternalStore(subscribe, () => current, () => null)
