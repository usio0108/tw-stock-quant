import "server-only"
import { createHmac, timingSafeEqual } from "node:crypto"
import { cookies, headers } from "next/headers"
import { redirect } from "next/navigation"

const COOKIE = "admin-session"
const DAYS = 7
const MAX_FAILURES = 5
const LOCK_MS = 60_000

// 單一伺服器、單一使用者，記在記憶體就夠；重新啟動會歸零
let failures = 0
let lockedUntil = 0

const password = () => process.env.ADMIN_PASSWORD ?? ""
const sign = (text: string) => createHmac("sha256", password()).update(text).digest("hex")

// 先各自雜湊成等長再比，避免從比對時間猜出密碼長度或內容
function same(a: string, b: string) {
  return timingSafeEqual(Buffer.from(sign(a)), Buffer.from(sign(b)))
}

export const adminEnabled = () => password() !== ""

export async function isAdmin(): Promise<boolean> {
  if (!adminEnabled()) return false
  const [expires, signature] = ((await cookies()).get(COOKIE)?.value ?? "").split(".")
  return Boolean(expires && signature) && same(signature, sign(expires)) && Number(expires) > Date.now()
}

/** 沒登入就回管理入口；每個管理頁都要自己呼叫，版面檔擋不住直接換頁 */
export async function requireAdmin() {
  if (!(await isAdmin())) redirect("/admin")
}

export async function signIn(input: string): Promise<string | null> {
  if (!adminEnabled()) return "還沒有設定管理密碼"
  if (Date.now() < lockedUntil) return "錯誤太多次，請 1 分鐘後再試"
  if (!same(input, password())) {
    failures += 1
    if (failures >= MAX_FAILURES) {
      failures = 0
      lockedUntil = Date.now() + LOCK_MS
    }
    return "密碼不對"
  }
  failures = 0
  const expires = String(Date.now() + DAYS * 86_400_000)
  const https = (await headers()).get("x-forwarded-proto") === "https"
  const store = await cookies()
  store.set(COOKIE, `${expires}.${sign(expires)}`, { httpOnly: true, sameSite: "strict", secure: https, path: "/", maxAge: DAYS * 86_400 })
  return null
}

export async function signOut() {
  (await cookies()).delete(COOKIE)
}
