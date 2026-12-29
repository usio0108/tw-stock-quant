"use client"

import { useEffect, useMemo, useRef } from "react"
import {
  createChart,
  createSeriesMarkers,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  ColorType,
  CrosshairMode,
  LineStyle,
  type IChartApi,
  type LogicalRange,
} from "lightweight-charts"
import type { Candle, VolumeBar, TimeValue, MacdPayload } from "@/lib/types"
import { boundChartZoom } from "@/lib/chart-zoom-bound"
import {
  STOCK_UP,
  STOCK_DOWN,
  MA_SHORT,
  MA_LONG,
  RSI_OVERBOUGHT,
  RSI_OVERSOLD,
} from "@/lib/chart-colors"

export type { Candle, VolumeBar, TimeValue, MacdPayload }

interface KlineChartProps {
  candles: Candle[]
  volume: VolumeBar[]
  sma20: TimeValue[]
  sma60: TimeValue[]
  volumeSma5: TimeValue[]
  volumeSma10: TimeValue[]
  rsi: TimeValue[]
  macd: MacdPayload
  kd: { k: TimeValue[]; d: TimeValue[] }
  atr14: TimeValue[]
  onReachStart?: () => void // 已經看到最左邊，還要往左拖或縮小
  olderStatus?: string
}

const MAIN_H = 500
const SUB_H = 120

// 趨勢箭頭：比較均線最後兩個點的方向，跟電視看盤軟體「均線數值旁加箭頭」的做法一樣
function trendArrow(series: TimeValue[]): string {
  if (series.length < 2) return ""
  const last = series[series.length - 1].value
  const prev = series[series.length - 2].value
  return last >= prev ? "↑" : "↓"
}

export function KlineChart({ candles, volume, sma20, sma60, volumeSma5, volumeSma10, rsi, macd, kd, atr14, onReachStart, olderStatus }: KlineChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const visibleRangeRef = useRef<LogicalRange | null>(null)
  const firstTimeRef = useRef<Candle["time"] | null>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const dragXRef = useRef<number | null>(null)

  function requestOlder() {
    const range = chartRef.current?.timeScale().getVisibleLogicalRange()
    if (range && range.from < 1) onReachStart?.()
  }

  const legend = useMemo(() => {
    const sma20Last = sma20[sma20.length - 1]?.value
    const sma60Last = sma60[sma60.length - 1]?.value
    return {
      sma20: sma20Last != null ? `SMA20 ${sma20Last.toFixed(2)}${trendArrow(sma20)}` : null,
      sma60: sma60Last != null ? `SMA60 ${sma60Last.toFixed(2)}${trendArrow(sma60)}` : null,
    }
  }, [sma20, sma60])

  useEffect(() => {
    if (!containerRef.current || !candles.length) return

    const chart = createChart(containerRef.current, {
      autoSize: true,
      height: MAIN_H + SUB_H * 5,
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

    // Pane 0 — K 線 + SMA20 + SMA60
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: STOCK_UP,
      downColor: STOCK_DOWN,
      borderUpColor: STOCK_UP,
      borderDownColor: STOCK_DOWN,
      wickUpColor: STOCK_UP,
      wickDownColor: STOCK_DOWN,
    }, 0)
    candleSeries.setData(candles)

    // 區間最高/最低價直接標在圖上（電視看盤軟體常見做法，不用自己在圖上找高低點）
    if (candles.length > 0) {
      const highest = candles.reduce((a, b) => (b.high > a.high ? b : a))
      const lowest = candles.reduce((a, b) => (b.low < a.low ? b : a))
      createSeriesMarkers(candleSeries, [
        { time: highest.time, position: "aboveBar", color: STOCK_UP, shape: "arrowDown", text: highest.high.toFixed(2) },
        { time: lowest.time, position: "belowBar", color: STOCK_DOWN, shape: "arrowUp", text: lowest.low.toFixed(2) },
      ])
    }

    const sma20Series = chart.addSeries(LineSeries, {
      color: MA_SHORT,
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    }, 0)
    sma20Series.setData(sma20)

    const sma60Series = chart.addSeries(LineSeries, {
      color: MA_LONG,
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    }, 0)
    sma60Series.setData(sma60)

    // Pane 1 — 成交量 + 均量線（MA5/MA10，跟主圖 SMA20/60 同一套短/長週期配色）
    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "vol",
    }, 1)
    volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.1, bottom: 0 } })
    volumeSeries.setData(volume)

    const volumeSma5Series = chart.addSeries(LineSeries, {
      color: MA_SHORT,
      lineWidth: 1,
      priceScaleId: "vol",
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    }, 1)
    volumeSma5Series.setData(volumeSma5)

    const volumeSma10Series = chart.addSeries(LineSeries, {
      color: MA_LONG,
      lineWidth: 1,
      priceScaleId: "vol",
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    }, 1)
    volumeSma10Series.setData(volumeSma10)

    // Pane 2 — RSI(14)
    const rsiSeries = chart.addSeries(LineSeries, {
      color: "#8B5CF6",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: true,
    }, 2)
    rsiSeries.setData(rsi)
    rsiSeries.createPriceLine({
      price: 70,
      color: RSI_OVERBOUGHT,
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: false,
      title: "超買",
    })
    rsiSeries.createPriceLine({
      price: 30,
      color: RSI_OVERSOLD,
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: false,
      title: "超賣",
    })

    // Pane 3 — MACD
    const macdLineSeries = chart.addSeries(LineSeries, {
      color: "#3B82F6",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    }, 3)
    macdLineSeries.setData(macd.line)

    const macdSignalSeries = chart.addSeries(LineSeries, {
      color: "#F59E0B",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    }, 3)
    macdSignalSeries.setData(macd.signal)

    const histSeries = chart.addSeries(HistogramSeries, {
      priceLineVisible: false,
      lastValueVisible: false,
    }, 3)
    histSeries.setData(
      macd.histogram.map((d) => ({
        ...d,
        color: d.value >= 0 ? `${STOCK_UP}80` : `${STOCK_DOWN}80`,
      }))
    )

    // Pane 4 — 台股遞迴 KD(9,3,3)
    const kSeries = chart.addSeries(LineSeries, {
      title: "K", color: MA_SHORT, lineWidth: 1, priceLineVisible: false,
    }, 4)
    kSeries.setData(kd.k)
    const dSeries = chart.addSeries(LineSeries, {
      title: "D", color: MA_LONG, lineWidth: 1, priceLineVisible: false,
    }, 4)
    dSeries.setData(kd.d)
    for (const price of [20, 80]) {
      kSeries.createPriceLine({ price, color: "#71717a", lineWidth: 1,
        lineStyle: LineStyle.Dashed, axisLabelVisible: false })
    }

    // Pane 5 — ATR(14)，價格單位，沒有漲跌方向
    const atrSeries = chart.addSeries(LineSeries, {
      title: "ATR14", color: "#a78bfa", lineWidth: 1, priceLineVisible: false,
    }, 5)
    atrSeries.setData(atr14)

    // 設定各 pane 高度
    const panes = chart.panes()
    // 用比例而不是 setHeight：逐一設高度時會互相擠壓，前幾個副圖會被壓扁
    panes.forEach((pane, i) => pane.setStretchFactor(i === 0 ? MAIN_H : SUB_H))

    // 縮到最小（最多資料）時，畫面兩側還是要有資料，不能拉出空白
    const disposeZoomBound = boundChartZoom(chart, containerRef.current, candles.length, visibleRangeRef.current == null)

    // 前面補了更舊的 K 棒時，編號整批後移，畫面要跟著移才會停在原處
    const shift = Math.max(0, candles.findIndex((candle) => candle.time === firstTimeRef.current))
    const range = visibleRangeRef.current
    if (range) chart.timeScale().setVisibleLogicalRange({ from: range.from + shift, to: range.to + shift } as LogicalRange)
    firstTimeRef.current = candles[0].time
    chartRef.current = chart

    return () => {
      chartRef.current = null
      visibleRangeRef.current = chart.timeScale().getVisibleLogicalRange()
      disposeZoomBound()
      chart.remove()
    }
  }, [candles, volume, sma20, sma60, volumeSma5, volumeSma10, rsi, macd, kd, atr14])

  return (
    <div>
      <p className="mb-2 text-xs text-muted-foreground">副圖由上至下：成交量、RSI、MACD、KD（黃 K／藍 D）、ATR（元）</p>
      <div className="relative">
      {(legend.sma20 || legend.sma60) && (
        <div className="absolute top-1.5 left-3 z-10 flex gap-3 text-xs tabular-nums pointer-events-none">
          {legend.sma20 && <span style={{ color: MA_SHORT }}>{legend.sma20}</span>}
          {legend.sma60 && <span style={{ color: MA_LONG }}>{legend.sma60}</span>}
        </div>
      )}
      {olderStatus && (
        <p role="status" className="absolute top-7 left-3 z-10 text-xs text-zinc-300 pointer-events-none">{olderStatus}</p>
      )}
      <div
        ref={containerRef}
        style={{ height: MAIN_H + SUB_H * 5 }}
        onWheelCapture={(e) => { if (e.deltaY > 0 || e.deltaX < 0) requestOlder() }}
        onPointerDownCapture={(e) => { dragXRef.current = e.clientX }}
        onPointerUpCapture={() => { dragXRef.current = null }}
        onPointerMoveCapture={(e) => {
          if (dragXRef.current == null || e.buttons === 0 || e.clientX - dragXRef.current < 40) return
          dragXRef.current = null // 一次拖曳只要一批
          requestOlder()
        }}
      />
      </div>
    </div>
  )
}
