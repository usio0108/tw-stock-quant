// 這份檔案是 Dashboard 所有 API 的合約，也是未來真正後端要回傳的形狀。
// Phase 9 換成真正後端時，只要回傳形狀符合這裡的定義，前端元件完全不用改。
// 詳見 NOTES.md「API 合約原則」。
//
// 每個 interface 上方都標註資料來源：
//   [真實]  現在就是真資料（yfinance / twstock，免金鑰，建皮期間直接接）
//   [mock]  現在是假資料，要等 Phase 1/4/5/6 的後端模組做完才能換真的，見各欄位後的對應 Phase

import type { Time } from "lightweight-charts"

// ─── /api/market ──────────────────────────────────────────────────────────────
// [真實] 每一項各自標資料日期，取不到的那一項為 null，不影響其他項。
// 市場環境另由 /api/market/context 提供。

export type MarketEnvironment = "多頭" | "盤整" | "空頭"

// 台灣景氣對策信號燈：紅燈過熱 / 黃紅燈轉熱 / 綠燈穩定 / 黃藍燈轉弱 / 藍燈衰退
export type BusinessCycleLight = "red" | "yellow-red" | "green" | "yellow-blue" | "blue"

export interface DailyValue {
  date: string // YYYY-MM-DD
  value: number
  change: number // 與前一筆的差
}

export interface MarketOverviewData {
  business_cycle: { month: string; score: number; light: BusinessCycleLight; label: string } | null // 國發會，每月
  usdtwd: DailyValue | null
  us10y: DailyValue | null // %
  institutional: { date: string; foreign: number; trust: number; dealer: number } | null // 上市買賣超，億元
  breadth: { date: string; up: number; down: number; flat: number; limit_up: number; limit_down: number } | null // 上市股票家數，漲跌停已含在漲跌內
  turnover: { date: string; value: number; volume: number } | null // 上市全部證券：億元、億股
}

// ─── /api/market/context ────────────────────────────────────────────────────────
// [真實] 每天凌晨計算；規則見 docs/reference/market-context.md

export interface MarketRisk {
  id: "foreign" | "usdtwd" | "us10y" | "breadth"
  value: number | null // 元／%／百分點／比例（0–1）
  active: boolean | null // null＝沒有資料
}

export interface MarketContext {
  as_of: string | null // null＝還沒計算過
  state: MarketEnvironment | null // null＝資料不齊，無法判定
  since: string | null // 目前狀態從哪一天開始
  pending: MarketEnvironment | null // 最近一天的條件和目前狀態不同，尚未滿 3 天
  taiex: number | null
  ma60: number | null
  risks: MarketRisk[]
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
  time: number // 假 UTC epoch（秒，台北壁鐘當 UTC）
  price: number
  avg_price: number | null // 來源計算的累計成交均價；指數沒有均價，為 null
  volume: number // 個股：股；指數：成交金額（元）
}

export interface IntradaySeries {
  prev_close: number | null // 平盤線：個股是當日參考價，指數是前一交易日收盤；取不到為 null
  points: IntradayPoint[]
}

// ─── /api/market/futures ────────────────────────────────────────────────────────
// [真實] 期交所每日盤後資料，不是即時

export interface FuturesData {
  date: string
  contract_month: string // 近月契約，YYYYMM
  tx_price: number // 一般時段最後成交價
  tx_change: number | null
  basis: number | null // 期貨 − 同一天的加權指數收盤；日期不同時為 null
  foreign_oi: number | null // 外資及陸資淨未平倉口數，正＝偏多、負＝偏空
  foreign_oi_date: string | null
}

// ─── /api/market/rankings ───────────────────────────────────────────────────────
// [真實] 證交所與櫃買中心同一天的收盤行情，只含普通股；除權息當日沒有可比基準的不列入

export interface RankedItem {
  ticker: string
  name: string
  value: number
  unit: string // "%"、"億元"
}

export interface SectorPerformance {
  name: string
  average: number // 同產業個股漲跌幅的簡單平均，%
  count: number // 計入平均的家數
  official: number | null // 證交所類股指數漲跌幅，%；沒有對應指數時 null
}

export interface MarketRankings {
  date: string
  markets: string[] // 含哪些市場；櫃買取不到同一天資料時只有上市
  sector_performance: SectorPerformance[]
  volume_leaders: RankedItem[]
  gainers: RankedItem[]
  losers: RankedItem[]
}

// ─── /api/market/news、/api/stock/[ticker]/news ─────────────────────────────────
// [真實] 大盤：中央社財經 RSS；個股：FinMind 彙整的媒體新聞（最近 3 天）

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
  url: string
}

export interface NewsList {
  items: NewsItem[] // 新到舊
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
  institutional: { date: string; foreign: number; trust: number; dealer: number }[] // 近 5 個交易日買賣超，張；外資不含外資自營商
  margin: { // 融資融券餘額，張；不能信用交易的股票為 null
    date: string
    margin_balance: number
    margin_balance_change: number
    short_balance: number
    short_balance_change: number
  } | null
  big_holder: { date: string; ratio: number } | null // 千張大戶占集保庫存比例 %，每週更新
  partial: boolean // true＝至少一個來源這次失敗，空的項目可能是暫時取不到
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
// [真實] 每天凌晨掃描後算好的買賣推薦（backend/screening/recommend.py）；和模擬交易帳戶無關

export interface BuyRecommendation {
  ticker: string
  name: string
  industry: string | null
  score: number // 技術分數 0–100，只用來排序，不是勝率
  close: number // 元；還原收盤
  max_price: number // 元；收盤加 2%，向下對齊跳動單位
  turnover: number // 元，近似成交值
  volume_ratio: number
  rsi: number | null
  roe: number // %
  revenue_yoy: number[] // %，近三個月，舊到新
  f_score: [number, number] // 可能的最低與最高分
  chip: ChipSignal[] | null // 只供參考，不影響排名；null＝籌碼還沒同步過
}

export interface SellRecommendation {
  ticker: string
  name: string
  close: number
  sma20: number
  recommended_on: string // YYYY-MM-DD；這一輪第一次推薦買進的日期
}

export interface Recommendations {
  as_of: string | null // 收盤資料日期；null＝還沒算過
  computed_at: string | null
  buys: BuyRecommendation[] // 依推薦順序
  sells: SellRecommendation[] // 以前推薦過、這天收盤跌破 20 日均線；只列一次
}

// ─── 中台 /screening/technical ───────────────────────────────────────────────────
// [真實] 每天凌晨用 technical-v1 規則掃描全市場普通股的結果

export interface TechnicalScan {
  as_of: string | null // 評分的交易日；null＝還沒掃描過
  scanned_at: string | null
  total: number
  counts: Partial<Record<string, number>> // 各狀態檔數，evaluated＝有評分
  passed: {
    ticker: string
    name: string
    industry: string | null
    score: number
    close: number
    turnover: number // 元；收盤價 × 成交股數，近似成交值
    volume_ratio: number
    rsi: number | null
    patterns: string[]
  }[] // 四項必要條件全部符合，成交值大的在前
}

// ─── 中台 /screening/fundamental ─────────────────────────────────────────────────
// [真實] 每天凌晨用四項基本面門檻掃描全市場普通股的結果，數字取自觀測站財報彙總與月營收

export type FundamentalScanStatus = "passed" | "failed" | "unknown"

export interface FundamentalScan {
  scanned_at: string | null // null＝還沒掃描過
  counts: Partial<Record<FundamentalScanStatus, number>>
  passed: {
    ticker: string
    name: string
    industry: string | null
    period: string // 採用的最新一季期末 YYYY-MM-DD
    roe: number // 近四季，%
    revenue_yoy: number[] // 最近三個月，舊到新，%
    revenue_month: string // YYYY-MM
    f_score: [number, number] // 可能的最低與最高分；相同代表九項都能計算
    technical: boolean // 最近一次技術掃描也符合
  }[] // ROE 高的在前
  statuses: Record<string, FundamentalScanStatus>
}

// ─── /api/screening/chip ────────────────────────────────────────────────────────
// [真實] 證交所、櫃買中心每日法人買賣超與融資；只列有訊號的股票

export interface ChipSignal {
  id: string
  positive: boolean // true＝法人買進，false＝融資狀況，只供觀察
  label: string
  days?: number // 連買天數；只有連買訊號有
  share?: number | null // 連買期間合計買超占發行股數，0–1；沒有股數時 null
  growth?: number // 融資 5 日增幅，0.1＝10%；只有融資大增訊號有
  balance?: number // 目前融資餘額（張）
}

export interface ChipSignals {
  as_of: string | null // null＝還沒同步過
  stocks: Record<string, ChipSignal[]>
  names: Record<string, string> // 有訊號的股票名稱
}

// [真實] 管理頁：同步任務狀態與最近 100 筆抓取紀錄

export interface AdminTask {
  id: string
  label: string
  state: "ok" | "partial" | "error" | "stale" | "never" // partial＝有幾頁沒抓到，error＝全部沒抓到
  finished_at: string | null
  failing: number // 最近仍在失敗的頁數
  data_date: string | null // YYYY-MM-DD 或 YYYY-MM
  days: { date: string; pages: number; failed: number }[] // 最近 30 天，舊到新；掃描類沒有逐次紀錄，是空的
}

export interface AdminStatus {
  tasks: AdminTask[]
  logs: { id: number; label: string; endpoint: string; started_at: string; status: "ok" | "empty" | "error"; row_count: number | null; error: string | null }[]
  backfill: { label: string; done: number; total: number; unit: "檔" | "天"; per_hour: number }[] // 歷史回補進度
  database_bytes: number
}

// ─── /api/version ───────────────────────────────────────────────────────────────
// [真實] 比對 GitHub main 的版本號

export interface VersionStatus {
  current: string
  latest: string | null // null＝這次查不到
  update_available: boolean
}

// ─── 中台 /admin/paper ──────────────────────────────────────────────────────────
// [真實] data/paper.db 的模擬交易；沒有帳戶時 accounts 是空的，不放假資料

export type PaperKind = "agent" | "rule" | "benchmark"

export interface PaperHolding {
  ticker: string
  name: string
  shares: number
  average_cost: number // 含買進手續費
  price: number | null
  is_live: boolean // true＝今天的即時價；false＝最近一次官方收盤價
  value: number | null // 市值（元）
  profit: number | null // 未實現賺賠（元）
  return_pct: number | null
  weight_pct: number | null
  stop_distance_pct: number | null // 再跌多少 % 碰到停損；負數＝已跌破；策略沒有固定停損時為 null
  sellable: number // 當天買進的不能當天賣
  frozen: boolean
}

/** 買賣頻率；天數都是交易日，買進隔天賣是 1 天 */
export interface PaperActivity {
  stocks: {
    ticker: string
    name: string
    buys: number // 有成交的買進委託數
    sells: number
    since: string | null // 目前這一輪的買進日；null＝已經全部賣出
    held_days: number | null // 目前這一輪已持有幾天
    rounds: number // 買進到全部賣出完成幾輪
    average_days: number | null // 完成的各輪平均持有幾天
  }[]
  buys: number
  sells: number
  average_days: number | null // null＝還沒有全部賣出過
  per_week: number | null // 平均每 5 個交易日買賣幾次；未滿 5 個交易日是 null
}

export interface PaperOrder {
  id: number
  ticker: string
  name: string
  side: "buy" | "sell"
  board: "lot" | "odd"
  shares: number
  filled: number
  limit: number
  status: "pending" | "filled" | "cancelled" | "expired"
  reason: string
  submitted_at: string
}

export type PaperEvent = { at: string } & (
  | { kind: "decision"; phase: "preopen" | "intraday"; text: string; rejected: string | null; thesis_holds: boolean | null }
  | { kind: "buy" | "sell" | "dividend" | "adjustment"; ticker: string; name: string; shares: number; price: number | null; cash: number; text: string | null }
)

export interface PaperAccount {
  id: number
  name: string
  kind: PaperKind
  strategy_version: string
  buy_logic: string
  sell_logic: string
  max_weight: number | null // null＝不設上限
  stop_loss: number | null // null＝由策略自己決定
  started_at: string
  initial_cents: number
  as_of: string | null // null＝還沒結算過，以下數字也是 null
  provisional: boolean // 最近一天是收盤後的暫定成績，開盤前會用官方收盤價校正
  days: number // 已結算的交易日數
  cash_cents: number // 戶頭裡的現金，已含已實現的賺賠
  holdings_cents: number | null // 持股市值（今天的即時價，沒有就用最近收盤價）；null＝有持股沒有價格
  priced_at: string | null // 即時價的報價時間；null＝用的是收盤價
  unrealized_cents: number | null // 未實現損益：持股市值減成本
  unrealized_pct: number | null
  equity_cents: number | null // 結算日的總資產（現金＋持股）
  return_pct: number | null
  day_change_pct: number | null
  max_drawdown_pct: number | null
  cash_pct: number | null
  market_pct: number | null // 同期間一直持有 0050 的報酬率
  market_curve: { date: string; return_pct: number }[]
  cost_pct: number // 手續費與稅占起始資金
  trades: number
  curve: { date: string; return_pct: number }[] // 從第一次買進開始，最前面是前一個交易日的 0%
  holdings: PaperHolding[]
  activity: PaperActivity
  events: PaperEvent[] // 新到舊
  orders: PaperOrder[] // 今天的委託
  frozen: { ticker: string; name: string; since: string; reason: string }[]
}

export interface PaperReport {
  rules: {
    initial_cents: number; max_odd_tickers: number
    commission_ppm: number; min_fee_cents: number; tax_ppm: number
  }
  accounts: PaperAccount[]
  engine_alert: string | null // 交易時間引擎停了或出錯
}
