import { redirect } from "next/navigation"
import { getSettings } from "@/lib/server-settings"

export default async function Home() {
  redirect(`/${(await getSettings()).home}`)
}
