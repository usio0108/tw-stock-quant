"use client"

import type { ComponentProps } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { Tabs } from "@base-ui/react/tabs"
import { Bookmark, LineChart, Sparkles, SlidersHorizontal, X } from "lucide-react"
import { SettingsView } from "@/components/settings-view"
import { openSettings, useSettingsTab, type SettingsTab } from "@/lib/settings-dialog"

const TABS = [
  ["general", "一般", SlidersHorizontal], ["stock", "個股與選股", LineChart], ["ai", "AI agent", Sparkles], ["watchlist", "自選股備份", Bookmark],
] as const

export function SettingsDialog({ aiEnabled, ...props }: Omit<ComponentProps<typeof SettingsView>, "tab"> & { aiEnabled: boolean }) {
  const tab = useSettingsTab()

  return (
    <Dialog.Root open={tab != null} onOpenChange={(open) => { if (!open) openSettings(null) }}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-70 bg-black/60 backdrop-blur-[2px] transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0" />
        <Dialog.Popup className="fixed z-70 flex flex-col overflow-hidden bg-zinc-950 text-foreground outline-none transition duration-150 data-ending-style:scale-98 data-ending-style:opacity-0 data-starting-style:scale-98 data-starting-style:opacity-0 motion-reduce:transition-none max-md:inset-0 md:left-1/2 md:top-1/2 md:h-[min(40rem,calc(100dvh-3rem))] md:w-[min(54rem,calc(100vw-3rem))] md:-translate-1/2 md:rounded-3xl md:border md:border-white/10 md:shadow-2xl md:shadow-black/60">
          <Tabs.Root orientation="vertical" value={tab ?? "general"} onValueChange={(value) => openSettings(value as SettingsTab)} className="flex min-h-0 flex-1 max-md:flex-col">
            <div className="flex shrink-0 flex-col bg-zinc-900/60 max-md:border-b md:w-52 md:border-r border-white/6">
              <Dialog.Title className="px-5 pb-2 pt-5 text-lg font-semibold text-white">設定</Dialog.Title>
              <Tabs.List className="flex gap-1 px-3 pb-3 pt-1 max-md:overflow-x-auto md:flex-col">
                {TABS.filter(([value]) => value !== "ai" || aiEnabled).map(([value, label, Icon]) => (
                  <Tabs.Tab key={value} value={value}
                    className="flex h-10 shrink-0 items-center gap-2.5 whitespace-nowrap rounded-xl px-3 text-sm text-zinc-400 outline-none transition-colors hover:bg-white/5 hover:text-white focus-visible:ring-2 focus-visible:ring-ring data-active:bg-white/10 data-active:font-medium data-active:text-white max-md:h-11">
                    <Icon size={16} aria-hidden="true" className="max-md:hidden" />{label}
                  </Tabs.Tab>
                ))}
              </Tabs.List>
              <Dialog.Description className="mt-auto px-5 pb-5 text-[0.8125rem] leading-relaxed text-zinc-500 max-md:hidden">變更會自動儲存，只套用在這個瀏覽器。</Dialog.Description>
            </div>
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              <h2 className="px-7 pb-3 pt-5 text-lg font-semibold text-white max-md:hidden">{TABS.find(([value]) => value === tab)?.[1]}</h2>
              <Tabs.Panel value={tab ?? "general"} className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-6 outline-none max-md:pt-5 md:px-6">
                <SettingsView {...props} tab={tab ?? "general"} />
              </Tabs.Panel>
            </div>
          </Tabs.Root>
          <Dialog.Close aria-label="關閉設定" className="absolute right-3 top-3 flex size-10 items-center justify-center rounded-xl text-zinc-400 outline-none hover:bg-white/8 hover:text-white focus-visible:ring-2 focus-visible:ring-ring max-md:size-11">
            <X size={18} aria-hidden="true" />
          </Dialog.Close>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
