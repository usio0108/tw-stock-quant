// 這份檔案是 Dashboard 所有 API 的合約，也是未來真正後端要回傳的形狀。
// Phase 9 換成真正後端時，只要回傳形狀符合這裡的定義，前端元件完全不用改。
// 詳見 NOTES.md「API 合約原則」。
//
// 每個 interface 上方都標註資料來源：
//   [真實]  現在就是真資料（yfinance / twstock，免金鑰，建皮期間直接接）
//   [mock]  現在是假資料，要等 Phase 1/4/5/6 的後端模組做完才能換真的，見各欄位後的對應 Phase

import type { Time } from "lightweight-charts"

// ─── /api/market ──────────────────────────────────────────────────────────────
// [mock] 景氣燈號、三大法人、市場廣度、環境結論——分別要等 Phase 1（資料管線）、
// Phase 5（FinMind 籌碼+總體）才有真資料。加權指數/櫃買指數已搬到 /api/market/indices（真實）。

export type MarketEnvironment = "多頭" | "盤整" | "空頭"
export type OperationIntensity = "積極" | "中性" | "保守"

// 台灣景氣對策信號燈：紅燈過熱 / 黃紅燈轉熱 / 綠燈穩定 / 黃藍燈轉弱 / 藍燈衰退
export type BusinessCycleLight = "red" | "yellow-red" | "green" | "yellow-blue" | "blue"

export interface MarketOverviewData {
  updated_at: string // ISO 8601
  business_cycle: { light: BusinessCycleLight; label: string } // mock，Phase 5：data.gov.tw #6099
  usdtwd: { value: number; change: number } // mock，但其實 yfinance USDTWD=X 就能拿到真的，先沒接
  us10y: { value: number; change: number } // mock，但 yfinance ^TNX 也能拿到真的，先沒接
  // 三大法人今日買賣超，單位：億元
  institutional: { foreign: number; trust: number; dealer: number } // mock，Phase 5：FinMind
  breadth: { up: number; down: number; flat: number; limit_up: number; limit_down: number } // mock，Phase 5：TWSE OpenAPI
  // 上市加權成交值（億元）/ 成交量（億股），跟 breadth 同一個來源，mock，Phase 5：TWSE OpenAPI
  turnover: { value: number; volume: number }
  environment: { verdict: MarketEnvironment; intensity: OperationIntensity } // mock，Phase 5：macro/context.py
}

// ─── /api/market/indices ────────────────────────────────────────────────────────
// [真實] Fugle：加權、櫃買；yfinance：道瓊/那斯達克/日經/上證

export interface IndexQuote {
  value: number
  change: number
  change_pct: number
  quoted_at: string | null // 來源報價時間，ISO +08:00
}

export interface GlobalIndex {
  name: string // 道瓊工業 / 那斯達克 / 日經225 / 上證指數
  value: number | null // 取不到為 null
  change_pct: number | null
  quoted_at: string | null // ISO，帶該市場當地時區
  is_open: boolean // 該市場盤中
}

export interface MarketIndicesData {
  taiex: IndexQuote | null // 加權指數（^TWII）
  // 取不到或開盤前還沒有點位時為 null，UI 顯示「—」。
  // 拿不到就回 null，不捏造 0——見 NOTES.md「資料誠實三條規則」。
  otc: IndexQuote | null
  global: GlobalIndex[]
}

// ─── /api/market/intraday、/api/stock/[ticker]/intraday ────────────────────────
// [真實] Fugle 日內 1 分 K，個股與大盤共用

export interface IntradayPoint {
  time: number // 假 UTC epoch（秒，台北壁鐘當 UTC）；格式化用 formatWallClockEpoch
  price: number
  avg_price: number | null // 來源計算的累計成交均價；指數沒有均價，為 null
  volume: number // 個股：股；指數：成交金額（元）
}

export interface IntradaySeries {
  prev_close: number | null // 平盤線：個股是當日參考價，指數是前一交易日收盤；取不到為 null
  points: IntradayPoint[]
}

// ─── /api/market/futures ────────────────────────────────────────────────────────
// [mock] 台指期、外資未平倉——ARCHITECTURE.md 目前沒有規劃期貨資料來源，要另外找（如券商 API），先 mock

export interface FuturesData {
  tx_price: number // 台指期近月價格
  tx_change: number
  basis: number // 正逆價差（期貨 - 現貨）
  foreign_oi: number // 外資台指期淨未平倉口數，正＝偏多、負＝偏空
}

// ─── /api/market/rankings ───────────────────────────────────────────────────────
// [mock] 類股/成交量/漲跌幅排行——需要全市場掃描，Phase 1 資料管線 + Phase 6 排行邏輯做完才能換真的

export interface RankedItem {
  ticker?: string // 個股排行才有；類股排行沒有
  name: string
  value: number
  unit: string // "%"、"億元" 等
}

export interface MarketRankings {
  sector_performance: RankedItem[] // 類股漲跌幅排行
  volume_leaders: RankedItem[] // 成交值排行
  gainers: RankedItem[] // 漲幅排行
  losers: RankedItem[] // 跌幅排行
}

// ─── /api/market/news、/api/stock/[ticker]/news ─────────────────────────────────
// [mock] 個股與大盤新聞——Phase 6 規劃用 feedparser 收 TWSE 重大訊息 RSS，範圍限持倉股，
// 全市場新聞牆要另外找來源，先 mock

// ─── /api/stock/[ticker]/announcements ─────────────────────────────────────────
// [真實] 公開資訊觀測站重大訊息，每日同步到 market.db

export interface Announcement {
  spoken_at: string // 發言時間，ISO +08:00
  title: string
  detail: string | null // 內文；回補的歷史公告沒有
  clause: string | null // 符合條款，例如 "第26款"
  occurred_on: string | null // 事實發生日，可能早於發言日
}

export interface AnnouncementHistory {
  records: Announcement[] // 新到舊
  covered_from: string | null // 資料庫最早日期；null＝還沒同步過
}

export interface NewsItem {
  time: string // ISO 8601
  title: string
  source: string
}

// ─── /api/stock/[ticker]?period=&interval= ─────────────────────────────────────
// 日/週/月 → time 是 "YYYY-MM-DD"；分鐘線（5m/15m/30m/60m）→ time 是 unix timestamp（秒）
// [真實] K 線來自中台；漲跌停價為交易所數字；指標由公式計算，K 線型態由 TA-Lib 辨識。

export interface Candle {
  time: Time
  open: number
  high: number
  low: number
  close: number
}

export interface VolumeBar {
  time: Time
  value: number
  color: string
}

export interface TimeValue {
  time: Time
  value: number
}

export interface MacdPayload {
  line: TimeValue[]
  signal: TimeValue[]
  histogram: TimeValue[]
}

export interface LatestMetrics {
  price: number
  // 當日漲跌：現價減交易所當日參考價，和目前看的週期無關；今日無成交或取不到報價時為 null
  change: number | null
  change_pct: number | null
  // 最後一根 K 棒相對前一根；只有一根時為 null
  bar_change: number | null
  bar_change_pct: number | null
  // 指標無法計算時為 null，不用中性值代替；數值未四捨五入，顯示時才處理
  rsi: number | null
  macd_position: "above" | "below" | "equal" | null // MACD 線相對訊號線目前的位置
  macd_cross: "golden" | "dead" | "none" | null // 本根是否剛發生交叉
  volume_ratio: number | null
  // 交易所當日漲跌停價（Fugle），跟目前看的週期無關。取不到，或該商品無漲跌幅限制時為 null。
  limit_up: number | null
  limit_down: number | null
  no_price_limit: boolean // true＝沒有漲跌幅限制（例如含海外成分的 ETF），不是資料缺失
  limit_date: string | null // 限制適用的交易日 YYYY-MM-DD
}

// K 線型態。[真實]：backend/indicators/pattern.py 用 TA-Lib 辨識，只回最近 5 根 K 棒內出現的
// 晨星／黃昏星／錘子線／上吊線／多頭吞噬／空頭吞噬，沒有就是空陣列。
export interface CandlePattern {
  time: Time
  name: string
  signal: "bullish" | "bearish"
}

export interface StockData {
  ticker: string
  name: string
  stale_adjust: false // true 時 API 回 503 與錯誤訊息，不提供舊價格／指標。
  // cache_only：來源這次回空，K 線停在本機庫存最後一根，不能當成剛更新的行情
  source_status: "fresh" | "cache_only"
  candles: Candle[]
  volume: VolumeBar[]
  sma20: TimeValue[]
  sma60: TimeValue[]
  volume_sma5: TimeValue[] // 成交量 5 期均量線（目前 K 線週期）
  volume_sma10: TimeValue[] // 成交量 10 期均量線
  rsi: TimeValue[]
  kd: { k: TimeValue[]; d: TimeValue[] } // 台股遞迴 KD(9,3,3)，起始 K/D=50
  atr14: TimeValue[] // Wilder ATR，單位與股價一致
  macd: MacdPayload
  patterns: CandlePattern[]
  latest: LatestMetrics
}

// ─── /api/stock/[ticker]/profile ────────────────────────────────────────────────
// [真實] 產業別/上市櫃別來自 twstock；本益比/股價淨值比/殖利率/股數來自交易所，52 週高低來自 Fugle，目標價來自 yfinance
// 月營收另由 /api/stock/[ticker]/fundamentals 回傳計算層結果。

// ─── /api/stock/[ticker]/dividends ──────────────────────────────────────────────
// [真實] FinMind 實際配發（已依除權息時股數調整）＋交易所已決議方案

export interface DividendRecord {
  period: string // 例如 "2026 第3季"、"2025 年度"
  cash: number // 元／股
  stock: number // 元／股
  ex_cash_date: string | null
  ex_stock_date: string | null
  cash_payment_date: string | null
  status: string | null // 只有「已決議、尚無除權息日」的列才有，內容是決議進度
}

export interface DividendHistory {
  records: DividendRecord[] // 新到舊
  partial: boolean // true＝有來源失敗，紀錄可能不完整
}

export interface MonthlyRevenue {
  month: string // YYYY-MM
  revenue: number | null // 新台幣元，顯示時才換算億元
  yoy: number | null // 年增率 %，去年同月缺值／為零時 null
  // 首次公布的時間證據；announced_at 是公司重大訊息時間，沒有時公布於 absent_at 與 first_seen_at 之間
  released: { announced_at: string | null; absent_at: string | null; first_seen_at: string } | null
}

export interface StockProfile {
  industry: string // twstock group
  listed_market: "上市" | "上櫃"
  // 缺值一律 null；有效零 EPS／零殖利率保留 0。
  market_cap: number | null // 億元，發行股數 × price_date 收盤價
  shares_outstanding: number | null // 已發行普通股數，億股
  paid_in_capital: number | null // 實收資本額，億元
  pe_ratio: number | null
  pb_ratio: number | null
  dividend_yield: number | null // %
  dividend_year: number | null // 殖利率採用的股利所屬年度（西元）
  valuation_period: string | null // 本益比／淨值比採用的財報，例如 2026Q3
  valuation_date: string | null // 本益比／淨值比／殖利率的行情日期 YYYY-MM-DD
  eps: number | null // 近四季每股盈餘，交易所口徑
  eps_period: string | null // 近四季的最後一季，例如 2026Q3
  week52_high: number | null
  week52_low: number | null
  price_date: string | null // 市值與 52 週高低的行情日期 YYYY-MM-DD
  analyst_target: number | null // 分析師平均目標價
  analyst_count: number | null // 提供目標價的分析師人數
  partial: boolean // true＝至少一個來源這次失敗，空欄位可能是暫時取不到
}

export type FundamentalStatus = "calculated_unverified" | "incomplete" | "pending_update" | "needs_review" | "insufficient_data" | "announcement_unverified" | "invalid_data" | "missing_data" | "source_error" | "service_outdated" | "unverified"

export interface FundamentalSupplement {
  ticker: string
  year: number
  source_url: string
  reviewed_on: string
  method: "manual_company_filing"
  basis: string
}

interface FundamentalRuleBase {
  status: FundamentalStatus
  condition_met: boolean | null
  passed: null
  reason: string | null
}

export interface EpsQuarter {
  period: string
  eps: number
  // 財報電子檔上傳時間；重編另列。官方查不到時 null
  filing: { uploaded_at: string | null; restated_at: string | null } | null
}

export type FundamentalRule = FundamentalRuleBase & (
  | { id: "eps_positive_four_quarters"; value: EpsQuarter[] | null }
  | { id: "roe_ttm"; value: { percent: number; periods: string[]; opening_period: string } | null }
  | { id: "revenue_yoy_three_months"; value: { period: string; yoy_percent: number }[] | null }
  | { id: "piotroski_f_score"; value: {
      year: number; score: number | null; score_max: number; known_signals: number
      signals: { id: string; passed: boolean | null; reason: string | null }[]
      inputs: { current: { supplement?: FundamentalSupplement; long_term_debt_source?: { year: number; source_url: string } }; previous: { supplement?: FundamentalSupplement } }
      limitations: string[]
    } | null }
)

export interface FundamentalAnalysis {
  ticker: string
  status: FundamentalStatus
  passed: null
  conditions_met?: boolean | null
  rules: FundamentalRule[]
  monthly_revenue?: MonthlyRevenue[]
  quality?: Record<string, { status: FundamentalStatus; source?: string; fetched_at?: string; latest_period?: string; issues?: string[]
    // 損益表、資產負債表與交易所最新一期的自動核對
    annual_check?: { status: "matched" | "needs_review" | "not_compared" | "source_error"; period?: string }
    official_check?: { status: "matched" | "needs_review" | "pending_update" | "not_compared" | "not_available" | "source_error"; period?: string; as_of?: string } }>
}

// ─── /api/stock/[ticker]/chip ───────────────────────────────────────────────────
// [mock] 個股層級籌碼面——Phase 5：FinMind TaiwanStockInstitutionalInvestorsBuySell /
// TaiwanStockMarginPurchaseShortSale / TaiwanStockShareholding（千張大戶）

export interface StockChipData {
  institutional: { date: string; foreign: number; trust: number; dealer: number }[] // 近 5 日，張數
  margin_balance: number // 融資餘額（張）
  margin_balance_change: number
  short_balance: number // 融券餘額（張）
  short_balance_change: number
  big_holder_ratio: number // 千張大戶持股比例 %
}

// ─── /api/stock/[ticker]/orderbook ──────────────────────────────────────────────
// [真實] Fugle 日內報價，與今日 K 棒同一份資料。盤前/盤後可能沒有掛單，
// asks/bids 長度可能小於 5（甚至是空陣列），UI 要處理這個狀況

export interface OrderBookLevel {
  price: number | null // null＝市價委託
  volume: number // 張
}

export interface OrderBookData {
  asks: OrderBookLevel[] // 委賣，由低到高 5 檔
  bids: OrderBookLevel[] // 委買，由高到低 5 檔
  quoted_at: string | null // 來源報價時間，ISO +08:00
  is_trial: boolean // 試撮中，尚未真正成交
  is_close: boolean // 已收盤，是最後一刻的掛單
}

// ─── /api/stock/search ────────────────────────────────────────────────────────────
// [真實] twstock.codes 本地代碼表，依代碼前綴或名稱關鍵字搜尋一般股票（排除權證/ETF/特別股）

export interface TickerSearchResult {
  ticker: string
  name: string
}

// ─── /api/screening ──────────────────────────────────────────────────────────────
// [mock] 選股評分、進場/停損、投組配置——這些是「計算」的結果，理論上是後端（隊友開發中）
// 的工作範圍，不是中台該抓的 raw 資料，所以現在整支 mock，等後端做完再換成真資料。

export interface ScreeningResult {
  rank: number
  ticker: string
  name: string
  score: number // 0–100
  reasons: { institutional: string; technical: string; fundamental: string } // 三層白話理由
  entry_low: number
  entry_high: number
  stop_loss: number
  stop_loss_pct: number // 相對進場價的跌幅 %，負數
  allocation_pct: number // 建議配置比例 %
}

export interface PortfolioAllocationItem {
  name: string // 股票名稱或「現金」
  pct: number
}

export interface ScreeningData {
  updated_at: string // ISO 8601
  market_environment: MarketEnvironment
  results: ScreeningResult[]
  allocation: PortfolioAllocationItem[]
}
