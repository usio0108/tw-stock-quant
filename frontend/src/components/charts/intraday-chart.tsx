"use client"

import { useEffect, useRef } from "react"
import {
  createChart,
  AreaSeries,
  LineSeries,
  HistogramSeries,
  ColorType,
  CrosshairMode,
  LineStyle,
  type AutoscaleInfo,
  type UTCTimestamp,
} from "lightweight-charts"
import type { IntradaySeries } from "@/lib/types"
import { boundChartZoom } from "@/lib/chart-zoom-bound"

import { NEUTRAL, STOCK_UP, STOCK_DOWN } from "@/lib/chart-colors"

const MAIN_H = 300
const SUB_H = 100

export function IntradayChart({ data }: { data: IntradaySeries }) {
  const containerRef = useRef<HTMLDivElement>(null)
  // 整段沒有成交量就不畫子圖，畫出來也只是一條沒有意義的空白線。
  const hasVolume = data.points.some((p) => p.volume > 0)

  useEffect(() => {
    if (!containerRef.current || !data.points.length) return

    const { prev_close: prevClose } = data
    const lastPrice = data.points[data.points.length - 1].price
    // 等於平盤用灰色；沒有平盤價就判斷不了漲跌，也用灰色，不拿今日價當基準
    const colorFor = (price: number) =>
      prevClose == null || price === prevClose ? NEUTRAL : price > prevClose ? STOCK_UP : STOCK_DOWN
    const lineColor = colorFor(lastPrice)
    const chartHeight = hasVolume ? MAIN_H + SUB_H : MAIN_H

    const chart = createChart(containerRef.current, {
      autoSize: true,
      height: chartHeight,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        panes: { separatorColor: "#3f3f46" },
        textColor: "#a1a1aa",
        fontFamily: "Inter, sans-serif",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#ffffff0a" },
        horzLines: { color: "#ffffff0f" },
      },
      crosshair: { mode: CrosshairMode.Magnet },
      timeScale: {
        borderColor: "#3f3f46",
        timeVisible: true,
        secondsVisible: false,
      },
      rightPriceScale: { borderColor: "#3f3f46" },
    })

    // Pane 0 — 價格（區域圖）+ 均價線 + 平盤參考線
    const priceSeries = chart.addSeries(AreaSeries, {
      lineColor,
      topColor: `${lineColor}33`,
      bottomColor: `${lineColor}00`,
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
      // 平盤線要一直看得到，才知道現在是漲是跌
      autoscaleInfoProvider: (original: () => AutoscaleInfo | null) => {
        const info = original()
        if (!info?.priceRange || prevClose == null) return info
        const { minValue, maxValue } = info.priceRange
        return { ...info, priceRange: { minValue: Math.min(minValue, prevClose), maxValue: Math.max(maxValue, prevClose) } }
      },
    }, 0)
    priceSeries.setData(data.points.map((p) => ({ time: p.time as UTCTimestamp, value: p.price })))
    if (prevClose != null) {
      priceSeries.createPriceLine({
        price: prevClose,
        color: "#71717a",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "平盤",
      })
    }

    // 指數沒有成交均價，不畫橘線
    const averages = data.points.flatMap((p) =>
      p.avg_price == null ? [] : [{ time: p.time as UTCTimestamp, value: p.avg_price }])
    if (averages.length) {
      const avgSeries = chart.addSeries(LineSeries, {
        color: "#F59E0B",
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      }, 0)
      avgSeries.setData(averages)
    }

    // Pane 1 — 成交量（指數畫的是成交金額）
    if (hasVolume) {
      const volumeSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: "volume" },
        priceScaleId: "vol",
      }, 1)
      volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.1, bottom: 0 } })
      volumeSeries.setData(
        data.points.map((p) => ({
          time: p.time as UTCTimestamp,
          value: p.volume,
          color: colorFor(p.price),
        }))
      )
    }

    const panes = chart.panes()
    panes.forEach((pane, i) => pane.setStretchFactor(i === 0 ? MAIN_H : SUB_H))

    // 縮到最小（最多資料）時，畫面兩側還是要有資料，不能拉出空白
    const disposeZoomBound = boundChartZoom(chart, containerRef.current, data.points.length, true)

    return () => {
      disposeZoomBound()
      chart.remove()
    }
  }, [data, hasVolume])

  return <div ref={containerRef} style={{ height: hasVolume ? MAIN_H + SUB_H : MAIN_H }} />
}
