"use server"

import { redirect } from "next/navigation"
import { signIn, signOut } from "@/lib/admin-auth"

export async function login(_: string | null, form: FormData): Promise<string | null> {
  const error = await signIn(String(form.get("password") ?? ""))
  if (error) return error
  redirect("/admin")
}

export async function logout() {
  await signOut()
  redirect("/admin")
}
