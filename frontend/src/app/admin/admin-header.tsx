import Link from "next/link"
import { cn } from "@/lib/utils"
import { logout } from "./actions"

const TABS = [["/admin", "Dashboard"], ["/admin/paper", "模擬交易"], ["/admin/docs", "資料參考書"]] as const

export function AdminHeader({ current }: { current: (typeof TABS)[number][0] }) {
  return (
    <div className="mx-auto flex max-w-[80rem] items-center justify-between gap-3 px-4 pt-4 md:px-6">
      <nav aria-label="管理" className="flex gap-1">
        {TABS.map(([href, label]) => (
          <Link key={href} href={href} aria-current={href === current ? "page" : undefined}
            className={cn("flex h-11 items-center rounded-lg px-3 text-sm", href === current ? "bg-zinc-800 font-medium text-white" : "text-zinc-400 hover:text-white")}>
            {label}
          </Link>
        ))}
      </nav>
      <form action={logout}>
        <button type="submit" className="h-11 rounded-lg border border-zinc-700 px-3 text-[0.8125rem] text-zinc-200 hover:bg-zinc-800">登出</button>
      </form>
    </div>
  )
}
