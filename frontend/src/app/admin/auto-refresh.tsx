"use client"

import { useEffect } from "react"
import { useRouter } from "next/navigation"

/** 分頁在前景時每分鐘重抓一次狀態 */
export function AutoRefresh() {
  const router = useRouter()
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) router.refresh() }, 60_000)
    return () => clearInterval(timer)
  }, [router])
  return null
}
