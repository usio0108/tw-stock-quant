"use client"

import type { ReactNode } from "react"
import { Popover } from "@base-ui/react/popover"
import { cn } from "@/lib/utils"

// 滑過、點按、鍵盤都能打開；手機沒有滑過，所以不用純 CSS 的提示框
export function InfoPopover({ label, trigger, className, children }: {
  label?: string; trigger: ReactNode; className?: string; children: ReactNode
}) {
  return (
    <Popover.Root>
      <Popover.Trigger openOnHover delay={150} aria-label={label}
        className={cn("rounded-sm text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring", className)}>
        {trigger}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} align="start" collisionPadding={12} className="z-50">
          <Popover.Popup className="max-w-72 rounded-md border border-zinc-700 bg-zinc-950 px-3 py-2 text-[0.8125rem] leading-relaxed text-zinc-200 shadow-lg shadow-black/40 outline-none">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}

/** 名稱下方的虛線代表有白話說明 */
export function Term({ children, help, className }: { children: ReactNode; help: ReactNode; className?: string }) {
  return (
    <InfoPopover trigger={children}
      className={cn("cursor-help text-[0.8125rem] text-zinc-400 underline decoration-zinc-600 decoration-dotted underline-offset-4 hover:text-zinc-100", className)}>
      {help}
    </InfoPopover>
  )
}
