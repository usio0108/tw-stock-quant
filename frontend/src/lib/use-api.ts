import { useCallback, useEffect, useState } from "react"

/** 讀一支 API；refreshKey 改變時重讀。重讀失敗會保留舊資料並標示 failed。 */
export function useApi<T>(url: string, refreshKey = 0) {
  const [data, setData] = useState<T | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const ctrl = new AbortController()
    fetch(url, { signal: ctrl.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        setData(await res.json())
        setFailed(false)
      })
      .catch(() => { if (!ctrl.signal.aborted) setFailed(true) })
    return () => ctrl.abort()
  }, [url, refreshKey, attempt])

  return { data, failed, retry: useCallback(() => setAttempt((n) => n + 1), []) }
}
