"use client"

import { useActionState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { login } from "./actions"

export function LoginForm() {
  const [error, action, pending] = useActionState(login, null)
  return (
    <form action={action} className="mt-4 space-y-3">
      <label htmlFor="admin-password" className="block text-sm text-zinc-200">密碼</label>
      <Input id="admin-password" name="password" type="password" autoComplete="current-password" required autoFocus
        aria-invalid={Boolean(error)} aria-describedby={error ? "admin-error" : undefined} className="h-11" />
      {error && <p id="admin-error" role="alert" className="text-sm text-amber-300">{error}</p>}
      <Button type="submit" disabled={pending} className="h-11 w-full">{pending ? "登入中" : "登入"}</Button>
    </form>
  )
}
