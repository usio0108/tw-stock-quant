"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Skeleton } from "@/components/ui/skeleton"
import { UpdatedAt } from "@/components/updated-at"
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
              <TableCell className="text-zinc-200">{item.name} <span className="text-xs text-muted-foreground">{item.count} 檔</span></TableCell>
              <TableCell className={`text-right tabular-nums ${changeColor(item.average)}`}>{percent(item.average)}</TableCell>
              <TableCell className={`text-right tabular-nums ${changeColor(item.official)}`}>{percent(item.official)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

export function RankingsSection() {
  const [data, setData] = useState<MarketRankings | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch("/api/market/rankings")
      .then(async (res) => {
        const json = await res.json()
        if (!res.ok) throw new Error(json.error ?? "Unknown error")
        setData(json)
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Failed to load data"))
  }, [])

  if (error) {
    return (
      <div>
        <p className="text-sm text-zinc-400 mb-2">排行榜</p>
        <div className="flex items-center justify-center h-64 text-sm text-muted-foreground">
          暫時無法載入排行榜（資料服務可能未啟動）
        </div>
      </div>
    )
  }

  if (!data) {
    return <Skeleton className="h-64 w-full bg-zinc-900" />
  }

  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between gap-2">
      <p className="text-sm text-zinc-400">
        排行榜 <span className="text-xs">· 收盤，{data.markets.join("、")}普通股{data.markets.length === 1 && "（櫃買中心資料暫時取不到）"}</span>
      </p>
      <UpdatedAt value={data.date} />
      </div>
      <Tabs defaultValue="sector">
        <TabsList className="mb-2 bg-zinc-900 border border-zinc-800">
          <TabsTrigger value="sector">類股漲跌幅</TabsTrigger>
          <TabsTrigger value="volume">成交值</TabsTrigger>
          <TabsTrigger value="gainers">漲幅排行</TabsTrigger>
          <TabsTrigger value="losers">跌幅排行</TabsTrigger>
        </TabsList>
        <TabsContent value="sector">
          <SectorTable items={data.sector_performance} />
          <p className="mt-2 text-xs leading-relaxed text-muted-foreground">個股平均把大小公司看成一樣重；官方指數只含上市，並以市值加權。兩者差很多，代表漲跌集中在少數大型股。</p>
        </TabsContent>
        <TabsContent value="volume">
          <RankTable items={data.volume_leaders} positiveIsUp={false} />
        </TabsContent>
        <TabsContent value="gainers">
          <RankTable items={data.gainers} positiveIsUp />
        </TabsContent>
        <TabsContent value="losers">
          <RankTable items={data.losers} positiveIsUp />
        </TabsContent>
      </Tabs>
    </div>
  )
}
