"use client"

import { LoadError, Panel } from "@/components/panel"
import { Row } from "@/components/market/row"
import { Skeleton } from "@/components/ui/skeleton"
import type { FuturesData } from "@/lib/types"
import { useApi } from "@/lib/use-api"
import { changeColor } from "@/lib/utils"

const signed = (value: number) => `${value > 0 ? "+" : ""}${value.toLocaleString()}`

export function FuturesCard({ refreshKey }: { refreshKey: number }) {
  const { data, failed, retry } = useApi<FuturesData>("/api/market/futures", refreshKey)
  return (
    <Panel id="futures" title="台指期" note="盤後，不含夜盤" updated={data?.date}>
      {!data ? (failed ? <LoadError what="期貨資料" retry={retry} /> : <Skeleton className="m-4 h-28 bg-zinc-800" />) : (
        <dl className="px-4">
          <Row label={`近月（${data.contract_month.slice(4)} 月）`} help="期貨價格反映市場對未來的預期，常比現貨更早反應消息。"
            value={data.tx_price.toLocaleString()} sub={data.tx_change == null ? "漲跌無資料" : signed(data.tx_change)} color={changeColor(data.tx_change)} />
          <Row label="正逆價差" help="期貨收盤減同一天的加權指數收盤。除息旺季的逆價差多半反映股利，不一定是看空。期貨與指數不是同一天時不計算。"
            value={data.basis == null ? "日期不同，不計算" : signed(data.basis)} color={data.basis == null ? "text-zinc-400" : changeColor(data.basis)} />
          <Row label="外資淨未平倉" help="負數代表空單較多。外資常用空單替手上的股票避險，負數不等於看壞大盤，看變化比看正負有用。"
            value={data.foreign_oi == null ? "—" : `${signed(data.foreign_oi)} 口`} color={changeColor(data.foreign_oi)} />
        </dl>
      )}
    </Panel>
  )
}
