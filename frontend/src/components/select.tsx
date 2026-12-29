import type { ComponentProps } from "react"
import { ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"

/** 原生下拉選單加上站內外觀；手機會用系統自己的選單 */
export function Select({ className, ...props }: ComponentProps<"select">) {
  return (
    <span className={cn("relative block", className)}>
      <select {...props}
        className="h-9 w-full cursor-pointer appearance-none rounded-lg border border-zinc-700 bg-zinc-800 pl-3 pr-8 text-sm text-zinc-100 outline-none hover:border-zinc-600 focus-visible:ring-3 focus-visible:ring-ring/50 max-md:h-11" />
      <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-400" />
    </span>
  )
}
