"use client"

import { useCallback, useEffect, useState, type ReactNode } from "react"
import { RotateCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Term } from "@/components/info-popover"
import { LoadError, Panel } from "@/components/panel"
import { Row } from "@/components/market/row"
import { UpdatedAt } from "@/components/updated-at"
import { MarketContextCard } from "@/components/market-context"
import { MarketIntradaySection } from "@/components/market/intraday-section"
import { FuturesCard } from "@/components/market/futures-card"
import { RankingsSection } from "@/components/market/rankings-section"
import { MarketNewsSection } from "@/components/market/news-section"
import type { BusinessCycleLight, MarketIndicesData, MarketOverviewData } from "@/lib/types"
import { changeColor, formatChange, formatDate, formatTimeShort } from "@/lib/utils"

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

export function MarketOverviewView() {
  const [data, setData] = useState<MarketOverviewData | null>(null)
  const [indices, setIndices] = useState<MarketIndicesData | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [manualKey, setManualKey] = useState(0) // 盤後資料只在手動重新整理時重讀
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

  const session = indices?.taiex?.quoted_at?.slice(0, 10)
  return (
    <div className="mx-auto max-w-[1280px] space-y-3 px-4 py-4 md:px-6">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-white">市場總覽</h1>
        <Button variant="outline" size="sm" className="border-zinc-700 max-md:h-11" onClick={() => { setManualKey((key) => key + 1); fetchData() }} disabled={loading}>
          <RotateCw size={14} className={loading ? "animate-spin" : ""} />
          重新整理
        </Button>
      </div>

      {failed.length > 0 && data && indices && (
        <p role="status" className="text-[0.8125rem] text-amber-300">
          {failed.join("、")}更新失敗，顯示的是上次成功的資料{updatedAt && `（${formatTimeShort(updatedAt.toISOString())}）`}。
        </p>
      )}

      {error && !(data && indices) ? (
        <div className="rounded-md border border-zinc-800 bg-zinc-900"><LoadError what="市場資料（資料服務可能未啟動）" retry={() => fetchData()} /></div>
      ) : !data || !indices ? <Skeleton className="h-28 w-full bg-zinc-900" /> : (
        <section id="cards" aria-label="今日行情" className="relative grid scroll-mt-4 grid-cols-2 divide-zinc-800 rounded-md border border-zinc-800 bg-zinc-900 max-lg:[&>div:nth-child(even)]:border-l max-lg:[&>div:nth-child(n+3)]:border-t [&>div]:border-zinc-800 lg:grid-cols-[1.15fr_1fr_1fr_1.35fr] lg:divide-x">
          {([["加權指數", indices.taiex, "台股大盤的整體溫度計，反映上市公司平均表現。"], ["櫃買指數", indices.otc, "上櫃公司的大盤指數，公司規模通常較小、波動較大。"]] as const).map(([label, quote, help]) => (
            <div key={label} className="min-w-0 px-4 py-3">
              <span className="flex items-center"><Term help={help}>{label}</Term></span>
              <p className={`mt-0.5 text-[1.4375rem] font-semibold leading-8 tabular-nums md:text-[1.75rem] md:leading-9 ${quote ? changeColor(quote.change) : "text-zinc-400"}`}>{quote ? quote.value.toLocaleString() : "—"}</p>
              <p className={`text-sm tabular-nums ${changeColor(quote?.change)}`}>{quote ? formatChange(quote.change, quote.change_pct) : "暫時取不到資料"}</p>
            </div>
          ))}
          <div className="min-w-0 px-4 py-3">
            <span className="flex items-center gap-2"><Term help="上市全部證券的成交金額，包含 ETF 與權證。金額越大代表交易越熱絡，不代表會漲。">成交值</Term><DateTag date={data.turnover?.date} session={session} /></span>
            <p className="mt-0.5 text-[1.4375rem] font-semibold leading-8 tabular-nums text-white md:text-[1.75rem] md:leading-9">{data.turnover ? Math.round(data.turnover.value).toLocaleString() : "—"}<span className="ml-1 text-sm font-normal text-zinc-300">億</span></p>
            <p className="text-sm tabular-nums text-zinc-300">{data.turnover ? `${data.turnover.volume} 億股` : "暫時取不到資料"}</p>
          </div>
          <div className="min-w-0 px-4 py-3">
            <span className="flex items-center gap-2"><Term help="上市股票的漲跌家數，漲停、跌停已包含在內。指數漲但下跌家數較多，代表只靠少數大型股撐著。">漲跌家數</Term><DateTag date={data.breadth?.date} session={session} /></span>
            {data.breadth ? <Breadth breadth={data.breadth} /> : <p className="mt-2 text-sm text-zinc-400">暫時取不到資料</p>}
          </div>
          {indices.taiex?.quoted_at && <span className="absolute right-3 top-2.5"><UpdatedAt value={indices.taiex.quoted_at} /></span>}
        </section>
      )}

      <MarketContextCard refreshKey={manualKey} />

      <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <MarketIntradaySection refreshKey={refreshKey} />
        <div className="grid content-start gap-3 md:max-lg:grid-cols-2">
          <Panel id="institutional" title="三大法人" note="上市買賣超" updated={data?.institutional?.date}>
            {!data ? <Skeleton className="m-4 h-28 bg-zinc-800" /> : !data.institutional ? <LoadError what="三大法人資料" retry={() => fetchData()} /> : (
              <dl className="px-4">
                {([["外資", data.institutional.foreign, "正數代表外國資金買進多於賣出，是三大法人中影響力最大的。"],
                  ["投信", data.institutional.trust, "本土基金的買賣，月底作帳行情前常見投信買超。"],
                  ["自營商", data.institutional.dealer, "券商自有資金，含避險部位，波動較大、參考性較低。"]] as const).map(([label, value, help]) => (
                  <Row key={label} label={label} help={help} value={`${fmtChange(value)} 億`} color={changeColor(value)} />
                ))}
              </dl>
            )}
          </Panel>
          <FuturesCard refreshKey={manualKey} />
        </div>
      </div>

      <Panel id="global" title="國際與總經">
        {!data || !indices ? <Skeleton className="m-4 h-16 bg-zinc-800" /> : (
          <dl className="grid grid-cols-2 gap-px bg-zinc-800 md:grid-cols-4 xl:grid-cols-7 [&>div]:bg-zinc-900 max-md:[&>div:last-child]:col-span-2 md:max-xl:[&>div:last-child]:col-span-2">
            <Macro label="景氣燈號" help="國發會每月公布，紅燈代表景氣過熱、綠燈穩定、藍燈低迷。這是獨立的燈號顏色，跟漲跌的紅綠無關。" when={data.business_cycle && formatDate(data.business_cycle.month)}
              value={data.business_cycle ? <><span className={`mr-1.5 inline-block size-2.5 rounded-full ${LIGHT_DOT[data.business_cycle.light]}`} />{data.business_cycle.label}</> : "—"} sub={data.business_cycle ? `${data.business_cycle.score} 分` : "暫時取不到"} />
            <Macro label="美元／台幣" help="數字變大是台幣貶值，外資較容易把錢撤出台股。" when={data.usdtwd && formatDate(data.usdtwd.date).slice(5)}
              value={data.usdtwd?.value.toFixed(3) ?? "—"} sub={data.usdtwd ? fmtChange(data.usdtwd.change) : "暫時取不到"} color={changeColor(data.usdtwd?.change)} />
            <Macro label="美債 10 年" help="殖利率快速走升，會壓抑高本益比成長股的估值。" when={data.us10y && formatDate(data.us10y.date).slice(5)}
              value={data.us10y ? `${data.us10y.value.toFixed(3)}%` : "—"} sub={data.us10y ? fmtChange(data.us10y.change) : "暫時取不到"} color={changeColor(data.us10y?.change)} />
            {indices.global.map((index) => (
              <Macro key={index.name} label={index.name} when={index.quoted_at && (index.is_open ? "盤中" : `${index.quoted_at.slice(5, 10).replace("-", "/")} 收盤`)}
                value={index.value?.toLocaleString() ?? "—"} sub={index.change_pct == null ? "暫時取不到" : `${fmtChange(Number(index.change_pct.toFixed(2)))}%`} color={changeColor(index.change_pct)} />
            ))}
          </dl>
        )}
      </Panel>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <RankingsSection refreshKey={manualKey} />
        <MarketNewsSection refreshKey={manualKey} />
      </div>
    </div>
  )
}

/** 資料不是最近一個交易日的才標日期，避免和即時指數混在一起看 */
function DateTag({ date, session }: { date?: string; session?: string }) {
  if (!date || !session || date === session) return null
  return <span className="rounded bg-zinc-800 px-1.5 text-xs tabular-nums text-zinc-300">{formatDate(date).slice(5)}</span>
}

function Breadth({ breadth }: { breadth: NonNullable<MarketOverviewData["breadth"]> }) {
  const total = breadth.up + breadth.flat + breadth.down
  return (
    <>
      <p className="mt-0.5 flex items-baseline justify-between text-[1.4375rem] font-semibold leading-8 tabular-nums md:text-[1.75rem] md:leading-9">
        <span className="text-red-400">{breadth.up.toLocaleString()}</span>
        <span className="text-emerald-400">{breadth.down.toLocaleString()}</span>
      </p>
      <div aria-hidden="true" className="my-1 flex h-1.5 gap-px overflow-hidden rounded-full">
        <span className="bg-red-500" style={{ width: `${(breadth.up / total) * 100}%` }} />
        <span className="bg-zinc-500" style={{ width: `${(breadth.flat / total) * 100}%` }} />
        <span className="flex-1 bg-emerald-500" />
      </div>
      <p className="flex flex-wrap justify-between gap-x-2 text-[0.8125rem] tabular-nums text-zinc-300">
        <span>漲停 {breadth.limit_up}</span><span>平盤 {breadth.flat}</span><span>跌停 {breadth.limit_down}</span>
      </p>
    </>
  )
}

function Macro({ label, help, value, sub, when, color = "text-zinc-300" }: {
  label: string; help?: string; value: ReactNode; sub: string; when?: string | null; color?: string
}) {
  return (
    <div className="min-w-0 px-4 py-2.5">
      <dt className="flex flex-wrap items-baseline justify-between gap-x-2 whitespace-nowrap">
        {help ? <Term help={help}>{label}</Term> : <span className="text-[0.8125rem] text-zinc-400">{label}</span>}
        {when && <span className="text-xs tabular-nums text-zinc-400">{when}</span>}
      </dt>
      <dd className="mt-0.5 flex flex-wrap items-baseline gap-x-2 tabular-nums">
        <span className="text-lg font-semibold text-white">{value}</span><span className={`text-sm ${color}`}>{sub}</span>
      </dd>
    </div>
  )
}
