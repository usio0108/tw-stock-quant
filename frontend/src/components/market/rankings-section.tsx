"use client"

import Link from "next/link"
import { Skeleton } from "@/components/ui/skeleton"
import { LoadError, Panel, StaleNote } from "@/components/panel"
import { useApi } from "@/lib/use-api"
import { HELP } from "@/lib/help"
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { MarketRankings, RankedItem, SectorPerformance } from "@/lib/types"
import { changeColor } from "@/lib/utils"

function RankTable({ items, positiveIsUp }: { items: RankedItem[]; positiveIsUp: boolean }) {
  return (
    <Table>
      <TableBody>
        {items.map((item, i) => (
          <TableRow key={item.ticker} className="border-zinc-800 hover:bg-zinc-900">
            <TableCell className="text-muted-foreground w-8">{i + 1}</TableCell>
            <TableCell className="text-zinc-200">
              <Link href={`/stock/${item.ticker}`} className="hover:underline">
                <span className="text-muted-foreground mr-1.5">{item.ticker}</span>
                {item.name}
              </Link>
            </TableCell>
            <TableCell
              className={`text-right tabular-nums ${
                !positiveIsUp ? "text-zinc-200" : changeColor(item.value)
              }`}
            >
              {positiveIsUp && item.value > 0 ? "+" : ""}
              {item.value.toLocaleString()}
              {item.unit}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function percent(value: number | null) {
  return value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`
}

function SectorTable({ items }: { items: SectorPerformance[] }) {
  return (
    <div className="max-h-96 overflow-y-auto">
      <Table>
        <TableHeader>
          <TableRow className="border-zinc-800 hover:bg-transparent">
            <TableHead className="text-zinc-400">產業</TableHead>
            <TableHead className="text-zinc-400 text-right">個股平均</TableHead>
            <TableHead className="text-zinc-400 text-right">官方指數</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((item) => (
            <TableRow key={item.name} className="border-zinc-800 hover:bg-zinc-900">
              <TableCell className="text-zinc-200">{item.name} <span className="text-[0.8125rem] text-zinc-400">{item.count} 檔</span></TableCell>
              <TableCell className={`text-right tabular-nums ${changeColor(item.average)}`}>{percent(item.average)}</TableCell>
              <TableCell className={`text-right tabular-nums ${changeColor(item.official)}`}>{percent(item.official)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

export function RankingsSection({ refreshKey }: { refreshKey: number }) {
  const { data, failed, retry } = useApi<MarketRankings>("/api/market/rankings", refreshKey)
  const note = data && `收盤，${data.markets.join("、")}普通股${data.markets.length === 1 ? "（櫃買中心資料暫時取不到）" : ""}`

  return (
    <Panel id="rankings" title="排行榜" help={HELP.rankings} note={note} updated={data?.date}>
      {!data ? (failed ? <LoadError what="排行榜" retry={retry} /> : <Skeleton className="m-4 h-64 bg-zinc-800" />) : (
        <Tabs defaultValue="sector" className="gap-0 p-3">
          {failed && <StaleNote className="mb-2 px-1" />}
          <TabsList className="mb-1 bg-zinc-950 max-md:h-11!">
            <TabsTrigger value="sector">類股</TabsTrigger>
            <TabsTrigger value="volume">成交值</TabsTrigger>
            <TabsTrigger value="gainers">漲幅</TabsTrigger>
            <TabsTrigger value="losers">跌幅</TabsTrigger>
          </TabsList>
          <TabsContent value="sector">
            <SectorTable items={data.sector_performance} />
            <p className="mt-2 px-1 text-[0.8125rem] leading-relaxed text-zinc-400">個股平均把大小公司看成一樣重；官方指數只含上市、依市值加權。差很多代表漲跌集中在少數大型股。</p>
          </TabsContent>
          <TabsContent value="volume"><RankTable items={data.volume_leaders} positiveIsUp={false} /></TabsContent>
          <TabsContent value="gainers"><RankTable items={data.gainers} positiveIsUp /></TabsContent>
          <TabsContent value="losers"><RankTable items={data.losers} positiveIsUp /></TabsContent>
        </Tabs>
      )}
    </Panel>
  )
}
