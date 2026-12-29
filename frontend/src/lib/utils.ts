import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// 全站日期時間格式統一：2026/07/02 13:00（24 小時制、不用上午/下午，避免中文 locale 預設格式跳來跳去）
export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("zh-TW", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
}

// 空間有限的地方用（新聞列表），省年份：07/02 13:00
export function formatTimeShort(iso: string): string {
  return new Date(iso).toLocaleString("zh-TW", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
}

// 分時／分鐘 K 的 time 是「假 UTC」epoch（台北壁鐘時間當 UTC 編碼，見 intraday.py），
// 必須用 UTC 解碼；用本地時區格式化會在台北多加 8 小時（09:00 變 17:00）。
export function formatWallClockEpoch(epochSec: number): string {
  return new Date(epochSec * 1000).toLocaleString("zh-TW", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "UTC",
  })
}

// 漲跌文字色：漲紅、跌綠、平盤或沒有資料用灰
export function changeColor(value: number | null | undefined): string {
  return !value ? "text-zinc-400" : value > 0 ? "text-red-400" : "text-emerald-400"
}

/** 漲跌標籤：淡底色加同色文字 */
export function changeTone(value: number | null | undefined): string {
  return `${changeColor(value)} ${!value ? "bg-zinc-400/10" : value > 0 ? "bg-red-400/12" : "bg-emerald-400/12"}`
}

export function formatChange(change: number | null | undefined, pct: number | null | undefined): string {
  if (change == null || pct == null) return "漲跌無資料"
  const sign = change > 0 ? "+" : ""
  return `${sign}${change.toFixed(2)} (${sign}${pct.toFixed(2)}%)`
}

// 純日期／月份字串（已經是 "2026-06-26"／"2026-06" 這種零填充格式），統一分隔符號成 "/"
export function formatDate(dateStr: string): string {
  return dateStr.replaceAll("-", "/")
}
