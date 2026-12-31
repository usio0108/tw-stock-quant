"use client"
import { useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { ChevronLeft, ChevronRight, BarChart2, LineChart, ListFilter, Lock, Settings, Star } from "lucide-react"
import { openSettings, useSettingsTab } from "@/lib/settings-dialog"

const navItems = [
  { label: "市場總覽", href: "/market",     match: "/market",    icon: BarChart2 },
  { label: "個股分析", href: "/stock",      match: "/stock",     icon: LineChart },
  { label: "自選股",   href: "/watchlist",  match: "/watchlist", icon: Star },
  { label: "每日選股", href: "/screening",  match: "/screening", icon: ListFilter },
]
const adminItem = { label: "管理", href: "/admin", match: "/admin", icon: Lock }

const itemClass = (active: boolean) => `flex min-h-11 items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors ${
  active ? "bg-sidebar-accent text-sidebar-primary font-medium" : "text-zinc-400 hover:text-white hover:bg-zinc-800"
}`
const tabClass = (active: boolean) => `flex-1 flex flex-col items-center justify-center gap-0.5 text-[0.6875rem] ${active ? "text-sidebar-primary" : "text-muted-foreground"}`

export function Sidebar() {
  const pathname = usePathname()
  const settingsOpen = useSettingsTab() != null
  const [collapsed, setCollapsed] = useState(false)
  // hidden at label text below lg unless the user hasn't collapsed AND viewport is lg+;
  // md (tablet) is always forced to icon-only regardless of the manual toggle
  const labelClass = collapsed ? "hidden" : "hidden lg:inline"
  const asideWidth = collapsed ? "lg:w-14" : "lg:w-60"

  function renderItem({ label, href, match, icon: Icon }: typeof adminItem) {
    const active = pathname.startsWith(match)
    return (
      <Link
        key={href}
        href={href}
        title={label}
        aria-label={label}
        aria-current={active ? "page" : undefined}
        className={itemClass(active)}
      >
        <Icon size={16} className="shrink-0" />
        <span className={labelClass}>{label}</span>
      </Link>
    )
  }

  function renderTab({ label, href, match, icon: Icon }: typeof adminItem) {
    return (
      <Link key={href} href={href} aria-label={label} className={tabClass(pathname.startsWith(match))}>
        <Icon size={18} />
        <span>{label}</span>
      </Link>
    )
  }

  return (
    <>
      {/* Desktop / tablet sidebar */}
      <aside
        className={`hidden md:flex shrink-0 flex-col h-screen w-14 ${asideWidth} bg-zinc-900 border-r border-zinc-800 transition-all duration-200`}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-3 py-4 border-b border-zinc-800 min-h-14">
          <div className={`${labelClass} flex-col leading-tight`}>
            <span className="text-sm font-semibold text-white tracking-tight">台股分析 </span>
            <a
              href="https://github.com/neilyonglu/tw-stock-quant"
              target="_blank"
              rel="noopener noreferrer"
              className="text-[0.6875rem] text-muted-foreground hover:text-zinc-300 transition-colors"
            >
              GitHub
            </a>
          </div>
          <button
            onClick={() => setCollapsed(!collapsed)}
            aria-label={collapsed ? "展開側欄" : "收合側欄"}
            className="hidden lg:flex items-center justify-center h-11 w-11 rounded-md text-zinc-400 hover:text-white hover:bg-zinc-800 transition-colors ml-auto"
          >
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          </button>
        </div>

        {/* Nav */}
        <nav className="flex-1 px-2 py-3 space-y-0.5">
          {navItems.map(renderItem)}
        </nav>
        <div className="border-t border-zinc-800 space-y-0.5 px-2 py-2">
          <button type="button" onClick={() => openSettings()} title="設定" aria-label="設定" aria-haspopup="dialog" className={`w-full ${itemClass(settingsOpen)}`}>
            <Settings size={16} className="shrink-0" />
            <span className={labelClass}>設定</span>
          </button>
          {renderItem(adminItem)}
        </div>
      </aside>

      {/* Mobile bottom nav */}
      <nav className="md:hidden fixed inset-x-0 bottom-0 z-50 h-14 flex items-stretch bg-zinc-900 border-t border-zinc-800">
        {navItems.map(renderTab)}
        <button type="button" onClick={() => openSettings()} aria-haspopup="dialog" className={tabClass(settingsOpen)}>
          <Settings size={18} />
          <span>設定</span>
        </button>
        {renderTab(adminItem)}
      </nav>
    </>
  )
}
