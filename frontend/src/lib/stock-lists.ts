import type { ChipSignal, ChipSignals } from "@/lib/types"

export interface SignalRow { ticker: string; name: string; signal: ChipSignal }

const MIN_MARGIN_LOTS = 500 // 融資原本只有幾張時，增幅沒有意義

function rows(chip: ChipSignals, pick: (signals: ChipSignal[]) => ChipSignal | undefined): SignalRow[] {
  return Object.entries(chip.stocks).flatMap(([ticker, signals]) => {
    const signal = pick(signals)
    return signal ? [{ ticker, name: chip.names[ticker] ?? ticker, signal }] : []
  })
}

const longer = (a: ChipSignal, b: ChipSignal) => b.days! - a.days! || (b.share ?? -1) - (a.share ?? -1)

/** 外資或投信連買：先比天數，再比買超占股本；同一檔只列較強的一方 */
export function institutionalStreaks(chip: ChipSignals) {
  return rows(chip, (signals) => signals.filter((s) => s.days != null).sort(longer)[0]).sort((a, b) => longer(a.signal, b.signal))
}

export function marginSurges(chip: ChipSignals) {
  return rows(chip, (signals) => signals.find((s) => s.growth != null && s.balance! >= MIN_MARGIN_LOTS)).sort((a, b) => b.signal.growth! - a.signal.growth!)
}
