"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { RotateCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Term } from "@/components/info-popover"
import { HELP } from "@/lib/help"
import { LoadError } from "@/components/panel"
import { StatCard } from "@/components/stat-card"
import { UpdatedAt } from "@/components/updated-at"
import { MarketContextCard } from "@/components/market-context"
import { MarketIntradaySection } from "@/components/market/intraday-section"
import { FuturesCards } from "@/components/market/futures-card"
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

function fmtChange(change: number) {
  return `${change > 0 ? "+" : ""}${change}`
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

  const latest = useRef(0)
  const fetchData = useCallback(async (silent = false) => {
    const turn = ++latest.current // 切回分頁會多送一次；較早送出的回應晚到時丟掉
    setRefreshKey((key) => key + 1)
    if (!silent) setLoading(true)
    // 兩個來源分開：一邊失敗時，那一邊保留舊值，另一邊照常更新
    const load = async <T,>(url: string, apply: (json: T) => void) => {
      const res = await fetch(url)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const json = await res.json()
      if (turn === latest.current) apply(json)
    }
    const results = await Promise.allSettled([
      load<MarketOverviewData>("/api/market", setData),
      load<MarketIndicesData>("/api/market/indices", setIndices),
    ])
    if (turn !== latest.current) return
    const names = ["市場總覽", "指數"].filter((_, i) => results[i].status === "rejected")
    setFailed(names)
    if (!names.length) setUpdatedAt(new Date())
    if (!silent || !names.length) setError(names.length ? names.join("、") : null)
    setLoading(false)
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
    <div className="mx-auto max-w-[80rem] space-y-3 px-4 py-4 md:px-6">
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
        <div className="surface"><LoadError what="市場資料（資料服務可能未啟動）" retry={() => fetchData()} /></div>
      ) : !data || !indices ? <CardSkeletons count={4} className="grid-cols-2 min-[1200px]:grid-cols-4" /> : (
        <section id="cards" aria-label="今日行情" className="grid scroll-mt-4 grid-cols-2 gap-3 min-[1200px]:grid-cols-4">
          {([["加權指數", indices.taiex, "上市公司的整體溫度計", HELP.taiex], ["櫃買指數", indices.otc, "上櫃公司，規模較小、波動較大", HELP.otc]] as const).map(([label, quote, hint, help]) => (
            <StatCard key={label} size="lg" label={label} value={quote?.value.toLocaleString() ?? "—"} updated={quote?.quoted_at ?? undefined}
              change={quote ? { text: formatChange(quote.change, quote.change_pct), value: quote.change } : undefined} hint={quote ? hint : "暫時取不到資料"} help={help} />
          ))}
          <StatCard size="lg" label={`成交值${staleDate(data.turnover?.date, session)}`} value={data.turnover ? Math.round(data.turnover.value).toLocaleString() : "—"} updated={data.turnover?.date}
            sub={data.turnover ? `億元，共 ${data.turnover.volume} 億股` : undefined} hint={data.turnover ? "越大代表交易越熱絡，不代表會漲" : "暫時取不到資料"} help="上市全部證券的成交金額，包含 ETF 與權證。" />
          {data.breadth ? <BreadthCard breadth={data.breadth} label={`漲跌家數${staleDate(data.breadth.date, session)}`} /> : <StatCard size="lg" label="漲跌家數" value="—" hint="暫時取不到資料" />}
        </section>
      )}

      <MarketContextCard refreshKey={manualKey} />

      <div className="grid gap-3 min-[1200px]:grid-cols-[minmax(0,2fr)_minmax(0,1.1fr)]">
        <MarketIntradaySection refreshKey={refreshKey} />
        <div className="grid grid-cols-2 gap-3 md:max-[1200px]:grid-cols-1">
          <section id="institutional" aria-label="三大法人上市買賣超" className="grid auto-rows-fr scroll-mt-4 gap-3 md:max-[1200px]:grid-cols-3">
            {!data ? [0, 1, 2].map((i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)
              : !data.institutional ? <div className="surface"><LoadError what="三大法人資料" retry={() => fetchData()} /></div>
              : ([["外資買賣超", data.institutional.foreign, "影響力最大的法人", "外國資金在上市股票的買進減賣出，正數代表買得比較多。只含上市，不含外資自營商。"],
                  ["投信買賣超", data.institutional.trust, "本土基金", "投信是本土基金公司。月底作帳行情前常見買超。"],
                  ["自營商買賣超", data.institutional.dealer, "券商自有資金", "包含避險部位，波動較大、參考性較低。"]] as const).map(([label, value, hint, help]) => (
                <StatCard key={label} label={label} value={`${fmtChange(value)} 億`} valueClassName={changeColor(value)} updated={data.institutional!.date} hint={hint} help={help} />
              ))}
          </section>
          <section id="futures" aria-label="台指期貨" className="grid auto-rows-fr scroll-mt-4 gap-3 md:max-[1200px]:grid-cols-3"><FuturesCards refreshKey={manualKey} /></section>
        </div>
      </div>

      {!data || !indices ? (!error && <CardSkeletons count={7} className="grid-cols-2 md:grid-cols-4 2xl:grid-cols-7" />) : (
        <section id="global" aria-label="國際與總經" className="grid scroll-mt-4 grid-cols-2 gap-3 md:grid-cols-12">
          <StatCard className="max-md:col-span-2 md:col-span-4" label="景氣燈號" value={data.business_cycle?.label ?? "—"} sub={data.business_cycle ? `${data.business_cycle.score} 分` : "暫時取不到"}
            dot={data.business_cycle ? LIGHT_DOT[data.business_cycle.light] : undefined} updated={data.business_cycle?.month}
            hint="紅燈是景氣過熱、綠燈穩定、藍燈低迷" help="國發會每月公布，約晚一個月，之後可能回頭修正。滿分 45 分，越高越熱。這是獨立的燈號顏色，跟漲跌的紅綠無關。" />
          <StatCard className="md:col-span-4" label="美元／台幣" value={data.usdtwd?.value.toFixed(3) ?? "—"} updated={data.usdtwd?.date}
            change={data.usdtwd ? { text: fmtChange(data.usdtwd.change), value: data.usdtwd.change } : undefined} hint={data.usdtwd ? "變大是台幣貶值，外資較易撤出" : "暫時取不到資料"} help={HELP.usdtwd} />
          <StatCard className="md:col-span-4" label="美債 10 年" value={data.us10y ? `${data.us10y.value.toFixed(3)}%` : "—"} updated={data.us10y?.date}
            change={data.us10y ? { text: fmtChange(data.us10y.change), value: data.us10y.change } : undefined} hint={data.us10y ? "升太快會壓抑成長股的估值" : "暫時取不到資料"} help={HELP.us10y} />
          {indices.global.map((index) => (
            <StatCard key={index.name} className="md:col-span-3" label={index.name} value={index.value?.toLocaleString() ?? "—"} updated={index.quoted_at ?? undefined}
              change={index.change_pct == null ? undefined : { text: `${index.change_pct > 0 ? "+" : ""}${index.change_pct.toFixed(2)}%`, value: index.change_pct }}
              hint={!index.quoted_at ? "暫時取不到資料" : index.is_open ? "盤中" : `${index.quoted_at.slice(5, 10).replace("-", "/")} 收盤`} help={HELP.global} />
          ))}
        </section>
      )}

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <RankingsSection refreshKey={manualKey} />
        <MarketNewsSection refreshKey={manualKey} />
      </div>
    </div>
  )
}

/** 資料不是最近一個交易日的才標日期，避免和即時指數混在一起看 */
function staleDate(date?: string, session?: string) {
  return date && session && date !== session ? `（${formatDate(date).slice(5)}）` : ""
}

function CardSkeletons({ count, className }: { count: number; className: string }) {
  return <div className={`grid gap-3 ${className}`}>{Array.from({ length: count }, (_, i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)}</div>
}

function BreadthCard({ breadth, label }: { breadth: NonNullable<MarketOverviewData["breadth"]>; label: string }) {
  const total = breadth.up + breadth.flat + breadth.down
  return (
    <div className="surface min-w-0 px-4 py-3.5">
      <div className="flex items-center justify-between gap-1">
        <Term help="上市股票的漲跌家數，漲停、跌停已包含在內。指數漲但下跌家數較多，代表只靠少數大型股撐著。">{label}</Term>
        <UpdatedAt value={breadth.date} />
      </div>
      <p className="mt-1.5 flex items-baseline justify-between text-[1.75rem] font-semibold leading-9 tracking-[-0.025em] tabular-nums">
        <span className="text-red-400"><span className="sr-only">上漲 </span>{breadth.up.toLocaleString()}</span>
        <span className="text-emerald-400"><span className="sr-only">下跌 </span>{breadth.down.toLocaleString()}</span>
      </p>
      <div aria-hidden="true" className="mt-1.5 flex h-1.5 gap-0.5 *:rounded-full">
        <span className="bg-red-400" style={{ width: `${(breadth.up / total) * 100}%` }} />
        <span className="bg-zinc-500" style={{ width: `${(breadth.flat / total) * 100}%` }} />
        <span className="flex-1 bg-emerald-400" />
      </div>
      <p className="mt-2 flex flex-wrap justify-between gap-x-2 text-[0.8125rem] tabular-nums text-zinc-400">
        <span>漲停 {breadth.limit_up}</span><span>平盤 {breadth.flat}</span><span>跌停 {breadth.limit_down}</span>
      </p>
    </div>
  )
}
