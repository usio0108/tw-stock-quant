"use client"

import { LoadError } from "@/components/panel"
import { StatCard } from "@/components/stat-card"
import { Skeleton } from "@/components/ui/skeleton"
import type { FuturesData } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { changeColor } from "@/lib/utils"

const signed = (value: number) => `${value > 0 ? "+" : ""}${value.toLocaleString()}`

/** 三張台指期卡片，直接放進外層的欄 */
export function FuturesCards({ refreshKey }: { refreshKey: number }) {
  const { data, failed, retry } = useApi<FuturesData>("/api/market/futures", refreshKey)
  if (!data) {
    return failed ? <div className="surface"><LoadError what="期貨資料" retry={retry} /></div>
      : [0, 1, 2].map((i) => <Skeleton key={i} className="h-28 rounded-2xl bg-zinc-900" />)
  }
  return (
    <>
      <StatCard label={`台指期 ${data.contract_month.slice(4)} 月`} value={data.tx_price.toLocaleString()} updated={data.date}
        change={{ text: data.tx_change == null ? "漲跌無資料" : signed(data.tx_change), value: data.tx_change }}
        hint={failed ? "更新失敗，是上次的資料" : "盤後價，不含夜盤"} help="期貨價格反映市場對未來的預期，常比現貨更早反應消息。這裡是最近月份契約。" />
      <StatCard label="正逆價差" value={data.basis == null ? "—" : signed(data.basis)} valueClassName={changeColor(data.basis)} updated={data.date}
        hint={data.basis == null ? "和指數日期不同，不計算" : "期貨減加權指數"}
        help="期貨收盤減同一天的加權指數收盤。除息旺季的逆價差多半反映股利，不一定是看空。期貨與指數不是同一天時不計算。" />
      <StatCard label="外資未平倉" value={data.foreign_oi == null ? "—" : `${signed(data.foreign_oi)} 口`} valueClassName={changeColor(data.foreign_oi)} updated={data.date}
        hint="負數是空單較多" help="外資台指期淨未平倉。外資常用空單替手上的股票避險，負數不等於看壞大盤，看變化比看正負有用。" />
    </>
  )
}
