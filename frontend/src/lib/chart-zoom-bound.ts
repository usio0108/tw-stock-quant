import type { IChartApi } from "lightweight-charts"

/**
 * Caps how far a lightweight-charts instance can be zoomed/panned out so the
 * visible range never exceeds the actual data span — the most-zoomed-out
 * state always has real data at both edges, never blank background.
 * Recomputes on container resize (e.g. sidebar collapse, viewport change).
 * With `fit`, the first layout shows the whole data span; the chart's width is
 * only known after the observer's first callback, so fitting once up front
 * would leave the newest bars off screen. Later resizes refit only when the
 * chart was fully zoomed out, for the same reason; a zoomed-in view is kept.
 * Returns a cleanup function to disconnect the resize observer.
 */
export function boundChartZoom(chart: IChartApi, container: HTMLElement, dataLength: number, fit: boolean): () => void {
  if (dataLength <= 0) return () => {}

  const timeScale = chart.timeScale()
  let minBarSpacing = 0

  function apply() {
    const width = timeScale.width() || container.clientWidth
    if (!width) return
    minBarSpacing = width / dataLength
    timeScale.applyOptions({
      fixLeftEdge: true,
      fixRightEdge: true,
      minBarSpacing,
    })
  }

  apply()
  let first = true
  let frame = 0
  const observer = new ResizeObserver(() => {
    const spacing = timeScale.options().barSpacing
    const previousMin = minBarSpacing
    apply()
    const refit = first ? fit : spacing <= Math.max(previousMin, minBarSpacing) * 1.02
    first = false
    if (!refit) return
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(() => { apply(); timeScale.fitContent() })
  })
  observer.observe(container)
  return () => { cancelAnimationFrame(frame); observer.disconnect() }
}
