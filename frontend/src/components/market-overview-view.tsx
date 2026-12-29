"use client"

import { useCallback, useEffect, useState } from "react"
import { RotateCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { StatCard } from "@/components/stat-card"
import { UpdatedAt } from "@/components/updated-at"
import { MarketIntradaySection } from "@/components/market/intraday-section"
import { GlobalIndicesRow } from "@/components/market/global-indices-row"
import { FuturesCard } from "@/components/market/futures-card"
import { RankingsSection } from "@/components/market/rankings-section"
import { MarketNewsSection } from "@/components/market/news-section"
import type { BusinessCycleLight, MarketIndicesData, MarketOverviewData } from "@/lib/types"
import { changeColor, formatTimeShort } from "@/lib/utils"

// 國發會官方景氣對策信號燈的 5 色分級，跟頁面其他地方的「紅漲綠跌」是不同的顏色系統
// （紅燈＝過熱，不等於「漲」；綠燈＝穩定，不等於「跌」），所以用色點而不是文字顏色，
// 避免使用者誤讀成漲跌方向。
const LIGHT_DOT: Record<BusinessCycleLight, string> = {
  red: "bg-red-500",
  "yellow-red": "bg-amber-500",
  green: "bg-emerald-500",
  "yellow-blue": "bg-sky-400",
  blue: "bg-blue-500",
}

function fmtChange(change: number, suffix = "") {
  const sign = change > 0 ? "+" : ""
  return `${sign}${change}${suffix}`
}

const BREADTH_ITEMS: Array<{ key: "up" | "down" | "flat" | "limit_up" | "limit_down"; label: string }> = [
  { key: "up", label: "上漲家數" },
  { key: "down", label: "下跌家數" },
  { key: "flat", label: "平盤家數" },
  { key: "limit_up", label: "漲停家數" },
  { key: "limit_down", label: "跌停家數" },
]

export function MarketOverviewView() {
  const [data, setData] = useState<MarketOverviewData | null>(null)
  const [indices, setIndices] = useState<MarketIndicesData | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [failed, setFailed] = useState<string[]>([])
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)

  const fetchData = useCallback(async (silent = false) => {
    setRefreshKey((key) => key + 1)
    if (!silent) setLoading(true)
    // 兩個來源分開：一邊失敗時，那一邊保留舊值，另一邊照常更新
    const load = async <T,>(url: string, apply: (json: T) => void) => {
      const res = await fetch(url)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      apply(await res.json())
    }
    const results = await Promise.allSettled([
      load<MarketOverviewData>("/api/market", setData),
      load<MarketIndicesData>("/api/market/indices", setIndices),
    ])
    const names = ["市場總覽", "指數"].filter((_, i) => results[i].status === "rejected")
    setFailed(names)
    if (!names.length) setUpdatedAt(new Date())
    if (!silent || !names.length) setError(names.length ? names.join("、") : null)
    if (!silent) setLoading(false)
  }, [])

  useEffect(() => {
    fetchData()
  }, [fetchData])

  // 定期背景刷新（指數/報價中台快取 30 秒 TTL），分頁在背景時暫停，切回前景立刻補刷一次
  useEffect(() => {
    function tick() {
      if (document.hidden) return
      fetchData(true)
    }
    const timer = setInterval(tick, 30_000)
    function onVisible() {
      if (!document.hidden) tick()
    }
    document.addEventListener("visibilitychange", onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener("visibilitychange", onVisible)
    }
  }, [fetchData])

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-6">
      {/* 標題列 */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-white">台股市場總覽</h1>
          <p className="text-xs text-muted-foreground mt-1">指數是即時報價，其餘是盤後資料，各區塊標示自己的資料日期。</p>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="border-zinc-700"
          onClick={() => fetchData()}
          disabled={loading}
        >
          <RotateCw size={14} className={loading ? "animate-spin" : ""} />
          重新整理
        </Button>
      </div>

      {failed.length > 0 && data && indices && (
        <p role="status" className="text-xs text-amber-400">
          {failed.join("、")}更新失敗，顯示的是上次成功的資料{updatedAt && `（${formatTimeShort(updatedAt.toISOString())}）`}。
        </p>
      )}

      {error && !(data && indices) ? (
        <div className="flex flex-col items-center justify-center gap-3 py-24 text-center px-6">
          <p className="text-sm text-zinc-200">暫時無法載入市場資料</p>
          <p className="text-xs text-muted-foreground">資料服務可能未啟動，可以按上方「重新整理」再試一次</p>
        </div>
      ) : (
      <>
      {/* 大盤分時走勢 */}
      <div id="intraday"><MarketIntradaySection refreshKey={refreshKey} /></div>

      {/* 五個指數/指標卡 */}
      <div id="cards" className="grid scroll-mt-4 grid-cols-2 md:grid-cols-5 gap-3">
        {loading || !data || !indices ? (
          [...Array(5)].map((_, i) => <Skeleton key={i} className="h-24 bg-zinc-900" />)
        ) : (
          <>
            <StatCard
              label="加權指數"
              value={indices.taiex ? indices.taiex.value.toLocaleString() : "—"}
              sub={
                indices.taiex
                  ? `${fmtChange(indices.taiex.change)} (${fmtChange(indices.taiex.change_pct)}%)`
                  : "暫時取不到資料"
              }
              valueClassName={
                indices.taiex ? changeColor(indices.taiex.change) : "text-zinc-500"
              }
              updated={indices.taiex?.quoted_at ?? undefined}
              hint="台股大盤的整體溫度計，反映上市公司平均表現"
            />
            <StatCard
              label="櫃買指數"
              value={indices.otc ? indices.otc.value.toLocaleString() : "—"}
              sub={
                indices.otc
                  ? `${fmtChange(indices.otc.change)} (${fmtChange(indices.otc.change_pct)}%)`
                  : "暫時取不到資料"
              }
              valueClassName={
                indices.otc ? changeColor(indices.otc.change) : "text-zinc-500"
              }
              updated={indices.otc?.quoted_at ?? undefined}
              hint="上櫃公司的大盤指數，公司規模通常較小、波動較大"
            />
            <StatCard
              label="景氣燈號"
              value={data.business_cycle?.label ?? "—"}
              sub={data.business_cycle ? `${data.business_cycle.score} 分` : "暫時取不到資料"}
              dot={data.business_cycle ? LIGHT_DOT[data.business_cycle.light] : undefined}
              updated={data.business_cycle?.month}
              hint="國發會每月公布，紅燈代表景氣過熱、綠燈穩定、藍燈低迷。這是獨立的燈號顏色，跟其他卡片的紅漲綠跌無關"
            />
            <StatCard
              label="USD/TWD"
              value={data.usdtwd?.value.toFixed(3) ?? "—"}
              sub={data.usdtwd ? fmtChange(data.usdtwd.change) : "暫時取不到資料"}
              valueClassName={changeColor(data.usdtwd?.change)}
              updated={data.usdtwd?.date}
              hint="台幣貶值（數字變大）時，外資較容易撤出台股"
            />
            <StatCard
              label="美債 10Y"
              value={data.us10y ? `${data.us10y.value.toFixed(3)}%` : "—"}
              sub={data.us10y ? fmtChange(data.us10y.change, " 個百分點") : "暫時取不到資料"}
              valueClassName={changeColor(data.us10y?.change)}
              updated={data.us10y?.date}
              hint="殖利率快速走升，會壓抑高本益比成長股的估值"
            />
          </>
        )}
      </div>

      {/* 國際指數 */}
      <div id="global" className="scroll-mt-4">
        {loading || !indices ? <Skeleton className="h-20 bg-zinc-900" /> : <GlobalIndicesRow indices={indices.global} />}
      </div>

      {/* 三大法人 */}
      <div id="institutional" className="scroll-mt-4">
        <p className="text-sm text-zinc-400 mb-2">上市三大法人買賣超（億元）</p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {loading || !data ? (
            [...Array(3)].map((_, i) => <Skeleton key={i} className="h-24 bg-zinc-900" />)
          ) : !data.institutional ? (
            <p className="text-sm text-muted-foreground">暫時取不到三大法人資料。</p>
          ) : (
            <>
              <StatCard
                label="外資"
                value={`${fmtChange(data.institutional.foreign)} 億`}
                valueClassName={changeColor(data.institutional.foreign)}
                updated={data.institutional.date}
                hint="正數代表外國資金買進多於賣出；外資是三大法人中影響力最大的"
              />
              <StatCard
                label="投信"
                value={`${fmtChange(data.institutional.trust)} 億`}
                valueClassName={changeColor(data.institutional.trust)}
                updated={data.institutional.date}
                hint="本土基金的買賣；月底作帳行情前常見投信買超"
              />
              <StatCard
                label="自營商"
                value={`${fmtChange(data.institutional.dealer)} 億`}
                valueClassName={changeColor(data.institutional.dealer)}
                updated={data.institutional.date}
                hint="券商自有資金，含避險部位，波動較大、參考性較低"
              />
            </>
          )}
        </div>
      </div>

      {/* 台指期貨 */}
      <div id="futures" className="scroll-mt-4">
        <p className="text-sm text-zinc-400 mb-2">台指期貨</p>
        <FuturesCard />
      </div>

      {/* 市場廣度與成交量 */}
      <div id="breadth" className="scroll-mt-4">
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <p className="text-sm text-zinc-400">上市市場廣度與成交量</p>
          {data?.breadth && <UpdatedAt value={data.breadth.date} />}
        </div>
        {loading || !data ? (
          <Skeleton className="h-20 bg-zinc-900" />
        ) : !data.breadth || !data.turnover ? (
          <p className="text-sm text-muted-foreground">暫時取不到市場廣度資料。</p>
        ) : (
          <div className="bg-zinc-900 border border-zinc-800 rounded-md p-4 flex flex-wrap justify-between gap-4">
            <div className="text-center">
              <p className="text-2xl font-semibold tabular-nums text-white">{data.turnover.value.toLocaleString()}</p>
              <p className="text-xs text-muted-foreground mt-1">成交值（億元）</p>
            </div>
            <div className="text-center">
              <p className="text-2xl font-semibold tabular-nums text-white">{data.turnover.volume}</p>
              <p className="text-xs text-muted-foreground mt-1">成交量（億股）</p>
            </div>
            {BREADTH_ITEMS.map(({ key, label }) => (
              <div key={key} className="text-center">
                <p className="text-2xl font-semibold tabular-nums text-white">
                  {data.breadth![key].toLocaleString()}
                </p>
                <p className="text-xs text-muted-foreground mt-1">{label}</p>
              </div>
            ))}
          </div>
        )}
        <p className="text-xs text-muted-foreground mt-2">家數只算上市股票，漲停、跌停已包含在上漲、下跌家數內；成交值與成交量包含 ETF、權證等全部上市證券</p>
      </div>

      {/* 排行榜 */}
      <div id="rankings" className="scroll-mt-4"><RankingsSection /></div>

      {/* 新聞快訊 */}
      <div id="news" className="scroll-mt-4"><MarketNewsSection /></div>

      <p className="text-xs leading-relaxed text-muted-foreground">市場環境與操作強度：尚未判定。判斷規則還沒定義與驗證，這裡只呈現可核實的數據，不給操作建議。</p>
      </>
      )}
    </div>
  )
}
