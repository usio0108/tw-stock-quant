import { createHash, timingSafeEqual } from "node:crypto"
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js"
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js"
import { z } from "zod"
import { buildCandidates, selectCandidates } from "@/lib/candidates"
import { DataServiceError, fetchFromDataService } from "@/lib/data-service-client"
import { runPythonModule } from "@/lib/run-python"
import type { ChipSignals, FundamentalAnalysis, FundamentalScan, MarketContext, MarketIndicesData, MarketOverviewData, StockChipData, StockData, StockProfile, TechnicalScan, TickerSearchResult } from "@/lib/types"

export const dynamic = "force-dynamic"

// 給使用者自己的 agent（Claude Code、Codex…）連線用。全部唯讀，資料與網站同一份。

const INSTRUCTIONS = `台股（上市、上櫃）看盤與選股資料，全部唯讀。
- 只知道公司名稱時，先用 search_stocks 查代碼。
- null 代表沒有資料，請照實說明，不要自己補數字；partial 或 unavailable 代表有來源這次取不到。
- 回答時附上資料日期。1 張＝1,000 股；台股用紅色代表上漲。
- 選股名單與籌碼訊號只是找股票的起點，不是買進建議。五年驗證：技術面條件看不出效果；法人連買之後只比平均多漲 0.1–0.3%，低於一次買賣約 0.585% 的成本；基本面條件還沒驗證。`

const MAX_ROWS = 30
const readOnly = { readOnlyHint: true, openWorldHint: false }
const ticker = z.string().regex(/^[0-9A-Za-z]{4,8}$/).describe("股票代碼，例如 2330")
const stockTicker = z.string().regex(/^\d{4}$/).describe("四位數股票代碼，例如 2330；不支援 ETF")

const reply = (data: unknown) => ({ content: [{ type: "text" as const, text: JSON.stringify(data) }] })

/** 只回傳可以給外面看的原因，細節留在伺服器紀錄 */
async function load<T>(what: string, source: Promise<T>): Promise<T> {
  try {
    return await source
  } catch (error) {
    console.error(`[mcp] ${what}`, error)
    throw new Error(error instanceof DataServiceError && error.status === 404 ? error.message : `${what}暫時無法取得`)
  }
}

/** 其中一項失敗不擋其他項；失敗的回 null 並列在 unavailable */
async function loadAll<T extends Record<string, Promise<unknown>>>(sources: T) {
  const unavailable: string[] = []
  const entries = await Promise.all(Object.entries(sources).map(async ([name, source]) =>
    [name, await load(name, source).catch(() => { unavailable.push(name); return null })]))
  return { ...Object.fromEntries(entries) as { [K in keyof T]: Awaited<T[K]> | null }, unavailable }
}

function createServer() {
  const server = new McpServer({ name: "tw-stock-quant", version: "1.0.0" }, { instructions: INSTRUCTIONS })

  server.registerTool("search_stocks", {
    description: "用代碼開頭或名稱關鍵字找股票，最多 8 筆。不含 ETF、權證、特別股。",
    inputSchema: { query: z.string().trim().min(1).max(20) }, annotations: readOnly,
  }, async ({ query }) => reply(await load("搜尋結果", fetchFromDataService<TickerSearchResult[]>(`/stocks/search?q=${encodeURIComponent(query)}`))))

  server.registerTool("get_stock_price", {
    description: "個股最新成交價、漲跌、漲跌停價、日 K 技術指標（SMA20／60、RSI14、KD、MACD、ATR14、量比、近 5 根型態）與最近 20 個交易日的 K 棒。K 棒是還原價；成交量單位是股。盤中最後一根還沒收完。",
    inputSchema: { ticker }, annotations: readOnly,
  }, async ({ ticker }) => {
    const data = await load("股價", runPythonModule<StockData | { error: string }>("get_stock_data", [ticker.toUpperCase(), "6mo", "1d"]))
    if ("error" in data) throw new Error(data.error)
    const last = (series: { value: number }[]) => series.at(-1)?.value ?? null
    const volumes = new Map(data.volume.map((bar) => [bar.time, bar.value]))
    return reply({
      ticker: data.ticker, name: data.name,
      source_status: data.source_status, // cache_only＝來源沒回應，是庫存的最後一筆
      last_bar_date: data.candles.at(-1)?.time ?? null,
      latest: data.latest,
      indicators: {
        sma20: last(data.sma20), sma60: last(data.sma60), k: last(data.kd.k), d: last(data.kd.d),
        macd_line: last(data.macd.line), macd_signal: last(data.macd.signal), atr14: last(data.atr14),
        volume_sma5: last(data.volume_sma5), volume_sma10: last(data.volume_sma10),
      },
      patterns: data.patterns,
      recent_bars: data.candles.slice(-20).map((bar) => ({ ...bar, volume: volumes.get(bar.time) ?? null })),
    })
  })

  server.registerTool("get_stock_fundamentals", {
    description: "個股估值（本益比、淨值比、殖利率、近四季 EPS、市值億元）與財報：最近四季 EPS、近四季 ROE %、F-score、近六個月營收（元）與年增率 %。condition_met 是研究用門檻，不是買進建議。第一次查可能要幾十秒。",
    inputSchema: { ticker: stockTicker }, annotations: readOnly,
  }, async ({ ticker }, { signal }) => {
    const { profile, analysis, unavailable } = await loadAll({
      profile: fetchFromDataService<StockProfile>(`/stocks/${ticker}/profile`),
      analysis: runPythonModule<FundamentalAnalysis>("screen_fundamental", [ticker], { timeout: 180_000, signal }),
    })
    if (!profile && !analysis?.rules?.length) throw new Error("找不到這檔股票，或基本面資料暫時無法取得")
    return reply({
      ticker, valuation: profile, status: analysis?.status ?? null,
      rules: analysis?.rules?.map((rule) => rule.id === "piotroski_f_score" && rule.value
        ? { ...rule, value: { year: rule.value.year, score: rule.value.score, known_signals: rule.value.known_signals, signals: rule.value.signals } }
        : rule) ?? null,
      monthly_revenue: analysis?.monthly_revenue?.map(({ month, revenue, yoy }) => ({ month, revenue, yoy })) ?? null,
      unavailable,
    })
  })

  server.registerTool("get_stock_chip", {
    description: "個股籌碼（盤後）：近 5 個交易日外資、投信、自營商買賣超（張，正數是買超）、融資融券餘額與增減（張）、千張大戶占集保庫存的比例 %（每週）。",
    inputSchema: { ticker }, annotations: readOnly,
  }, async ({ ticker }) => reply(await load("籌碼資料", fetchFromDataService<StockChipData>(`/stocks/${ticker.toUpperCase()}/chip`))))

  server.registerTool("get_screening", {
    description: `每天凌晨全市場掃描的選股名單，最多回 ${MAX_ROWS} 檔。technical＝均線多頭排列、MACD、動能、量能四項都符合；fundamental＝四季都賺錢、ROE>12%、近三月營收年增、F-score≥6；both＝兩面都符合。f_score 是可能的最低與最高分。turnover 是元。`,
    inputSchema: {
      list: z.enum(["both", "technical", "fundamental"]).default("both"),
      institutional_buying: z.boolean().default(false).describe("只列法人正在買的股票"),
    }, annotations: readOnly,
  }, async ({ list, institutional_buying }) => {
    const { technical, fundamental, chip, unavailable } = await loadAll({
      technical: fetchFromDataService<TechnicalScan>("/screening/technical"),
      fundamental: fetchFromDataService<FundamentalScan>("/screening/fundamental"),
      chip: fetchFromDataService<ChipSignals>("/screening/chip"),
    })
    // 缺了必要的來源時，空名單會被誤讀成「沒有股票符合」
    if ((list !== "fundamental" && !technical?.as_of) || (list !== "technical" && !fundamental?.scanned_at) || (institutional_buying && !chip?.as_of)) {
      throw new Error("這份名單需要的掃描結果還沒準備好，或暫時無法取得")
    }
    const rows = selectCandidates(buildCandidates(technical, fundamental, chip),
      { view: list, query: "", industry: "", chipOnly: institutional_buying, minTurnover: 0, sort: list === "fundamental" ? "roe" : "turnover", desc: true })
    return reply({
      technical_as_of: technical?.as_of ?? null, fundamental_scanned_at: fundamental?.scanned_at ?? null, chip_as_of: chip?.as_of ?? null,
      total: rows.length, sorted_by: list === "fundamental" ? "ROE 高到低" : "成交值大到小",
      stocks: rows.slice(0, MAX_ROWS), unavailable,
    })
  })

  server.registerTool("get_market", {
    description: "大盤概況：加權與櫃買指數、國際指數、三大法人買賣超（億元）、漲跌家數、成交值（億元）、美元台幣、美債 10 年、景氣燈號，以及中期環境（多頭／盤整／空頭，是風險提醒，不是漲跌預測）。",
    annotations: readOnly,
  }, async () => {
    const { indices, overview, context, unavailable } = await loadAll({
      indices: fetchFromDataService<MarketIndicesData>("/market/indices"),
      overview: fetchFromDataService<MarketOverviewData>("/market/overview"),
      context: fetchFromDataService<MarketContext>("/market/context"),
    })
    return reply({ indices, overview, context, unavailable })
  })

  return server
}

const digest = (text: string) => createHash("sha256").update(text).digest()

export async function POST(request: Request) {
  const token = process.env.MCP_TOKEN
  if (!token) return Response.json({ error: "還沒有設定 MCP_TOKEN，接口未開放" }, { status: 404 })
  if (!timingSafeEqual(digest(request.headers.get("authorization") ?? ""), digest(`Bearer ${token}`))) {
    return Response.json({ error: "金鑰不對" }, { status: 401, headers: { "WWW-Authenticate": "Bearer" } })
  }
  // 無狀態：每次請求各自一組，不留連線
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true })
  await createServer().connect(transport)
  return transport.handleRequest(request)
}
