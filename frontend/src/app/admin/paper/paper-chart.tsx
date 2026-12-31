"use client"

import { useEffect, useRef, useState } from "react"
import { ColorType, createChart, CrosshairMode, LineSeries, LineStyle, type ISeriesApi } from "lightweight-charts"
import { boundChartZoom } from "@/lib/chart-zoom-bound"
import { formatDate } from "@/lib/utils"

export interface PaperLine {
  id: string
  label: string
  color: string
  dashed: boolean
  points: { date: string; return_pct: number }[]
}

const percent = (value: number) => `${value > 0 ? "+" : ""}${value.toFixed(2)}%`

/** 報酬率曲線；上方圖例平常顯示最新值，滑過圖表時顯示那一天的值 */
export function PaperChart({ lines }: { lines: PaperLine[] }) {
  const container = useRef<HTMLDivElement>(null)
  const [hovered, setHovered] = useState<string | null>(null)

  useEffect(() => {
    const element = container.current
    if (!element) return
    const chart = createChart(element, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#a1a1aa", fontFamily: "Inter, sans-serif", fontSize: 11 },
      grid: { vertLines: { visible: false }, horzLines: { color: "#ffffff0f" } },
      crosshair: { mode: CrosshairMode.Magnet },
      timeScale: { borderColor: "#3f3f46" },
      rightPriceScale: { borderColor: "#3f3f46", scaleMargins: { top: 0.12, bottom: 0.1 } },
      localization: { priceFormatter: percent, dateFormat: "yyyy/MM/dd" },
    })
    const series: ISeriesApi<"Line">[] = lines.map((line) => {
      const item = chart.addSeries(LineSeries, {
        color: line.color, lineWidth: 2, lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid, priceLineVisible: false,
      })
      item.setData(line.points.map((point) => ({ time: point.date, value: point.return_pct })))
      return item
    })
    // 起點 0% 一直看得到，才知道現在是賺是賠
    series[0]?.createPriceLine({ price: 0, color: "#71717a", lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "" })
    chart.subscribeCrosshairMove((event) => setHovered(typeof event.time === "string" ? event.time : null))
    const dispose = boundChartZoom(chart, element, Math.max(...lines.map((line) => line.points.length)), true)
    return () => { dispose(); chart.remove() }
  }, [lines])

  const shownDate = hovered ?? lines.flatMap((line) => line.points.at(-1)?.date ?? []).sort().at(-1)
  return (
    <>
      <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1 px-4 pt-1 text-[0.8125rem]">
        {lines.map((line) => {
          const value = hovered ? line.points.find((point) => point.date === hovered)?.return_pct : line.points.at(-1)?.return_pct
          return (
            <span key={line.id} className="flex items-center gap-2 text-zinc-300">
              <span aria-hidden="true" className="w-5 border-t-2" style={{ borderColor: line.color, borderStyle: line.dashed ? "dashed" : "solid" }} />
              {line.label}<span className="font-medium tabular-nums text-white">{value == null ? "—" : percent(value)}</span>
            </span>
          )
        })}
        {shownDate && <span className="ml-auto tabular-nums text-zinc-400">{formatDate(shownDate)}</span>}
      </div>
      <div ref={container} role="img" className="mt-2 h-72 w-full px-1 pb-2 md:h-80"
        aria-label={`報酬率曲線。${lines.map((line) => `${line.label} ${line.points.length ? percent(line.points.at(-1)!.return_pct) : "沒有資料"}`).join("，")}`} />
    </>
  )
}
