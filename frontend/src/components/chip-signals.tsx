import { TableCell } from "@/components/ui/table"
import type { ChipSignals } from "@/lib/types"

// 紅＝法人在買；琥珀＝融資過熱的提醒，不是漲跌
export function ChipCell({ chip, ticker }: { chip: ChipSignals | null; ticker: string }) {
  const signals = chip?.stocks[ticker] ?? []
  return (
    <TableCell className="text-xs">
      {signals.length === 0 ? <span className="text-zinc-500">—</span> : (
        <ul className="space-y-0.5">
          {signals.map((signal) => (
            <li key={signal.id} className={signal.positive ? "text-red-400" : "text-amber-400"}>
              {signal.positive ? "" : "⚠ "}{signal.label}
            </li>
          ))}
        </ul>
      )}
    </TableCell>
  )
}
