import "server-only"
import { cookies } from "next/headers"

// API key 只放在使用者自己瀏覽器的 httpOnly cookie：網頁程式讀不到，伺服器用完就忘，不進資料庫。
const COOKIE = "ai-key"

export const getAiKey = async () => (await cookies()).get(COOKIE)?.value
/** 給畫面確認用的末四碼 */
export const getAiKeyHint = async () => (await getAiKey())?.slice(-4) ?? null

export async function setAiKey(key: string | null) {
  const store = await cookies()
  if (key) store.set(COOKIE, key, { httpOnly: true, sameSite: "strict", path: "/", maxAge: 34_560_000 })
  else store.delete(COOKIE)
}
