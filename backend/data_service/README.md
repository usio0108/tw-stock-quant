# 資料中台（data_service）

負責向外部來源（Fugle、yfinance、twstock、FinMind）抓取 + 記憶體 TTL 快取資料，前端與後端都跟這裡要資料，
不要自己重打外部 API。完整背景見 [../../ARCHITECTURE.md](../../ARCHITECTURE.md)「一、三層架構：中台 / 前端 / 後端」。

## 啟動

```bash
uv run uvicorn backend.data_service.main:app --reload --port 8001
```

啟動後可以直接開 http://localhost:8001/docs 看互動式 API 文件（FastAPI 自動產生）。

## Endpoints

| Method | Path | 說明 | TTL |
|---|---|---|---|
| GET | `/health` | 存活檢查 | — |
| GET | `/stocks/search?q=` | 依代碼前綴或名稱關鍵字搜尋股票（只回一般股票，排除權證/ETF），回 `[{ticker, name}]` | 3600s |
| GET | `/stocks/{ticker}/candles?period=&interval=&warmup=` | raw OHLCV + 成交量 + 漲跌停價 + 當日報價（`quote`：成交價與參考價）。`warmup=true` 會多回 `display_from` 之前的 K 棒，供計算指標 | 60s |
| GET | `/stocks/{ticker}/profile` | 產業別/上市櫃別/本益比/股價淨值比/殖利率（附財報季度與日期）/發行股數/資本額/市值/52週高低/EPS/分析師目標價；`partial: true` 代表有來源失敗 | 1800s，公司基本資料 6 小時 |
| GET | `/stocks/{ticker}/fundamentals?dataset=&start_date=&end_date=` | FinMind 原始損益／資產負債／現金流／月營收／股利；各次查一類 | 1800s |
| GET | `/stocks/{ticker}/dividends` | 近五年股利與已決議未除息方案，新到舊；`partial: true` 代表有來源失敗 | 1800s／6 小時 |
| GET | `/stocks/{ticker}/announcements` | 重大訊息最近 50 則，讀 market.db；`covered_from: null` 代表還沒同步過 | 不快取 |
| GET | `/stocks/{ticker}/orderbook` | 五檔委買委賣（張）、來源報價時間、試撮／收盤狀態；`price: null` 是市價委託 | 30s |
| GET | `/stocks/{ticker}/intraday` | 今日 1 分鐘分時走勢 | 30s |
| GET | `/market/indices` | 加權指數/櫃買指數/道瓊/那斯達克/日經/上證 | 30s |
| GET | `/market/intraday` | 加權指數今日 1 分鐘分時走勢 | 30s |
| GET | `/market/overview` | 景氣燈號、匯率、美債、上市三大法人、市場廣度與成交值；各項附自己的日期，失敗的項目為 null | 30 分鐘（景氣 24 小時） |
| GET | `/market/futures` | 台指期近月收盤、價差、外資未平倉 | 30 分鐘 |
| GET | `/market/rankings` | 類股、成交值、漲跌幅排行 | 30 分鐘 |
| GET | `/admin/status?task=&errors_only=` | 管理頁：各同步任務狀態與最近 100 筆抓取紀錄；中台不對外開放，登入由前端檢查 | 不快取 |
| GET | `/version` | 目前版本與 GitHub 上的版本；`latest: null` 代表查不到 | 6 小時 |
| GET | `/admin/paper` | 管理頁：模擬交易各帳戶的報酬率、持股與紀錄，讀 paper.db；`accounts` 是空的代表還沒開戶 | 不快取 |
| GET | `/paper/watch?account_id=&ticker=` | AI 模擬帳戶決策用的即時行情：加權指數、持股、等待中的委託與指定股票，最多 12 檔 | 報價不快取，漲跌停 5 分鐘 |
| POST | `/paper/accounts` | 開新的 AI 模擬帳戶 | — |
| DELETE | `/paper/accounts/{id}?name=` | 停用 AI 模擬帳戶，紀錄保留 | — |
| POST | `/paper/decisions` | 送出 AI 模擬帳戶的決策與委託；違反規則回 409 | — |
| DELETE | `/paper/orders/{id}` | 取消 AI 模擬帳戶的委託；違反規則回 409 | — |
| GET | `/market/context` | 最近一次算出的市場環境與四項風險；`as_of: null` 代表還沒算過 | 不快取 |
| GET | `/market/news` | 中央社財經新聞 | 10 分鐘 |
| GET | `/screening/recommendations` | 最近一天的買賣推薦；`as_of: null` 代表還沒算過 | 不快取 |
| GET | `/screening/technical` | 最近一次全市場技術掃描，讀 market.db；`as_of: null` 代表還沒掃描過 | 不快取 |
| GET | `/screening/fundamental` | 最近一次全市場基本面掃描：合格名單與每檔狀態；`scanned_at: null` 代表還沒掃描過 | 不快取 |
| GET | `/screening/chip` | 最近交易日有籌碼訊號的股票；`as_of: null` 代表還沒同步過 | 不快取 |
| GET | `/screening/stocks/{ticker}` | 一檔股票對每條選股規則的結果與數字，取自最近一次掃描；`passed: null` 代表無法判定 | 不快取 |
| GET | `/stocks/{ticker}/chip` | 近 5 日法人、融資融券、千張大戶 | 30 分鐘 |
| GET | `/stocks/{ticker}/news` | 最近 3 天媒體新聞 | 30 分鐘 |

`interval` 支援 `1m`／`5m`／`15m`／`30m`／`60m`／`1d`／`1wk`／`1mo`；`period` 沿用 yfinance 的字串格式，例如 `period=6mo&interval=1d`、`period=1d&interval=5m`。

### 基本面原始資料

```text
GET /stocks/2330/fundamentals?dataset=income_statement&start_date=2022-01-01
GET /stocks/6488/fundamentals?dataset=monthly_revenue&start_date=2024-01-01
```

`dataset` 必填，支援以下五個值；起日預設「台北今年往前四年的 1 月 1 日」，
迄日預設台北今日。日期須符合 `start_date ≤ end_date ≤ 今日`，按上游 `date` 篩選。

| dataset | FinMind dataset | 用途 |
|---|---|---|
| `income_statement` | `TaiwanStockFinancialStatements` | 各期 EPS、淨利、營收與毛利等原始科目；另附 `upload_dates`（最近四季與下一季財報檔案的上傳、重編時間）與 `official_annual`（最近年報兩個年度的數字），資產負債表同 |
| `balance_sheet` | `TaiwanStockBalanceSheet` | 資產、負債、權益等原始科目 |
| `cash_flow` | `TaiwanStockCashFlowsStatement` | 營業現金流、資本支出與股本交易等原始科目 |
| `monthly_revenue` | `TaiwanStockMonthRevenue` | 月營收本值，保留年份、月份與 `create_time`；另附 `release_dates`（各月份首次公布的時間證據，讀 market.db） |
| `dividends` | `TaiwanStockDividend` | 股利政策、除息與付款日期，不等同已領取股息 |

成功回 `{ticker, source:"FinMind", dataset, start_date, end_date, fetched_at, records}`；
`dataset` 是上游完整名稱。`records` 依 `date` 升冪，原始列與欄位不做改名、縮放、
補零或比率計算；有效的 0、負值、null 與空字串均保留。`fetched_at` 是 UTC 抓取時間，
快取命中時保留原時間。實際科目完整度依個股與期間而異，拿到資料表不等於每項規則都可計算。

**期間與單位**：財報的 `date` 是報表期末，不是公告日；不可一律當作單季或直接年化。
月營收所屬月要看 `revenue_year`／`revenue_month`，例如 `date=2026-10-01` 可對應 9 月營收。
月營收 `create_time` 是 FinMind 入庫日，舊資料可能空字串，不是正式公告日。
一般金額以來源本值保留（常見為新台幣元），EPS／每股股利為元／股，其他科目可能是股數或比率；
計算前須核對科目與單位，不可對整張表統一乘千或除億。EPS 配股／分割的跨季股數基準也可能不同。
這是目前可取得的歷史資料，`end_date` **不提供當時可知資料的回測保證**。

沒有資料回 404；股票／日期／dataset 不合法回 404 或 422；上游限額回 503，
連線／授權／格式異常回 502，逾時回 504。失敗不快取、不回空成功、不自動補 mock。
每次僅查指定類型，沿用現有 TTL；尚未包含全市場批次與集中限速。

`FINMIND_TOKEN` 選填，只放 Authorization header。Docker Compose 讀根目錄 `.env`
並傳入中台；本機 uvicorn 不會自行載入 `.env`，有填 token 時改用：

```bash
uv run --env-file .env uvicorn backend.data_service.main:app --reload --port 8001
```

匿名額度耗盡或授權失敗會明確回報，不保證永久免金鑰可用。原 `/profile`、
前端月營收透過獨立研究入口換真；本中台入口仍只回 raw。
資料定義見 [FinMind 官方文件](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/)。
原始入口尚未自動辨識公告更新延遲或阻擋跨來源差異，計算前必須處理這些限制。
計算層現提供 `uv run python -m backend.api.check_fundamentals 2330`，依人工查核紀錄回報
已知更新落後與數值差異；不改此 raw 合約，也不把未驗證資料當已通過篩選。

### 上市／上櫃與股票清單

個股路徑使用裸代碼，例如 `/stocks/2330/candles`、`/stocks/6488/candles`，不帶後綴。
共用 `backend.data.universe.yahoo_symbol()` 依已安裝的 `twstock.codes` 選上市 `.TW`、
上櫃 `.TWO`；K 線、前收盤、基本面、分時與 SQLite 鍵一致。Fugle 一律用裸代碼。
成功回傳欄位與 endpoints 不變；未知、帶後綴或不支援市場的代碼回 404 + `{"detail":"..."}`，
不再把未知代碼猜成上市或上櫃。新掛牌若不在本機表內，需先更新代碼表。

搜尋與 `backend.data.universe.stock_universe()` 共用普通股清單（含創新板），排除 ETF／權證／特別股及興櫃。
已知 ETF 等仍可經裸代碼直接查詢，僅不進入一般股票搜尋與選股清單。
清單函式回 `ticker`、`name`、`market`、`symbol`，按代碼排序；沒有另增 HTTP endpoint。
在根目錄執行 `uv run python -m backend.data.universe` 可離線印出上市／上櫃數量，這是安裝快照而非即時掛牌名單。

### 回傳格式的兩個注意事項（2026-07-29 起）

**1. 拿不到的數值一律是 `null`，不會是 `0`。** 這個系統的產出會影響真實投資決策，捏造一個看起來合法的 `0` 比留白危險。目前已知會是 `null` 的欄位：

- `/market/indices` 的 `taiex` / `otc`，以及 `global` 各項的數值——來源失敗，或開盤前還沒有點位時
- `/stocks/{ticker}/candles` 的 `limit_up` / `limit_down`——來源取不到，或 `no_price_limit` 為 `true`（該商品沒有漲跌幅限制）時
- `/stocks/{ticker}/profile` 的各數值欄位（`market_cap`、`shares_outstanding`、`pe_ratio` 等）

**2. `candles` 多了 `stale_adjust` 欄位（布林）。** `true` 代表偵測到除權息、但整段重抓失敗，**這批價格仍是平移前的舊還原價**。拿去跑回測會得到錯的績效，請當作「這次資料不可信、稍後重取」處理。正常情況是 `false`。

重抓失敗時庫存不變，下次請求會重新偵測；成功時整檔一次替換，並清除行情記憶體快取。

另外，`limit_up`/`limit_down` 是交易所公布的價格，適用日期見 `limit_date`，跟查詢的 `interval` 無關。

## 給後端（計算層）的邊界

中台**只做抓取 + 快取**，不算任何技術指標或評分。SMA/RSI/MACD、K 線型態辨識、選股評分、
投組優化這些「計算」都是後端的工作——跟中台要 raw candles，自己算完再回傳給前端。
唯一例外是 `/market/context` 與 `/screening/` 底下的端點：市場環境、`recommendations`、`technical` 與 `fundamental` 由排程算好，這裡只讀出結果；`chip` 的計算很輕，請求時由 `backend.screening.chip` 現算。

錯誤一律回傳標準 HTTP 狀態碼（例如 Fugle 失敗或未設金鑰是 503，查無資料是 404 + `{"detail": "..."}`），不是 200 + `{"error": ...}`。

## 快取

兩層：

1. **記憶體 TTL**（`cache.py`）：依資料更新頻率分三級——近即時資料（五檔/分時/大盤指數）30s、
   K 線 60s、基本面 1800s。重啟清空、多實例不共享。
2. **SQLite 持久化**：`sources/adjusted.py` 把 Fugle 還原日 K 存進 `data/market.db`，週／月 K 由日 K 彙整。
   最多每 10 分鐘核對一次最近幾根，價格不同就整檔重抓替換。分鐘 K 不落地：昨天以前的部分快取 30 分鐘，今天的部分跟著 K 線快取。
   `sources/official.py` 另以 `data/cache.db` 的 `official_filings` 表儲存官方財報原件、SHA 與抓取時間，
   有效原件快取 24 小時，重啟保留。見下方[官方年度財報原件](#官方年度財報原件)。

對外 HTTP contract 不受快取層影響，回傳格式與純現抓完全一致。

各抓取函式最多保存256筆結果，按寫入順序淘汰，過期結果於下一次存取清理。
固定64把分段鎖避免鎖集合隨查詢增長；相同key只由一個請求取數，不同key碰撞時可能串行。

持久化 key 使用完整市場代碼，如 `2330.TW`、`6488.TWO`。既有資料表保持相容，另新增待還原狀態表；既有上市
快取沿用；上櫃只讀寫 `.TWO`，舊錯誤後綴的 `.TW` 資料不刪除、不視為上櫃快取。

## 官方年度財報原件

`GET /stocks/{ticker}/official-financials?year=2025&refresh=false`

新增獨立路由，既有 fundamentals 合約不變。`ticker` 使用既有上市／櫃代碼驗證，
`year` 必填且為 2019 起已結束的西元年度，無效年度 422、代碼 404。
`refresh=true` 強制重新取得；預設有效最新文件 SQLite 快取 24 小時。

回傳 `ticker`、`filing_year`、`source=MOPS`、`source_url`、`sha256`、`fetched_at`、
`cache_hit`、`encoding`（成功時）、`status`、`records`、`issues`、
`equity_issued`、`equity_evidence`、`can_screen=false`。每筆 records 含 `period`、`field`、`tag`、
`value`（依 scale 換算的整數元或 null）、`unit=TWD`、`status`。
涵蓋指定年度（`year`）與前一年度（`year - 1`）年底的非流動借款、公司債與租賃三個指定標籤。
`equity_evidence` 保留兩年度普通股欄事實與期初／變動／期末勾稽。
`equity_issued` 依變動原因判為 true、false 或 null（原因不明），不更新 F-score 人工補充資料。
文件驗證失敗回 `status=invalid_data`；HTTP 200 不表示抽取成功。
上游拒絕／限流回 503、逾時 504、其他取得失敗 502，不轉傳上游敏感訊息。
原件保存 `data/cache.db`，沿用既有 Docker data volume。
此路由不比對 FinMind、不計算指標；批次比對由後端 CLI 執行。
用法見 [查核指令](../../docs/reference/fundamental-screening.md#查核指令)。
