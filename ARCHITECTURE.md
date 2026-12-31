# 整體架構

> ✅ 已完成　🟡 部分完成　⬜ 尚未開始。進度見 [todo.md](todo.md)，決策原因與踩坑見 [NOTES.md](NOTES.md)。

**目標**：定期掃描全市場 → 四層篩選 → 投組配置 → Telegram 推播。不依賴付費黑盒子。

使用者的投資與程式都是入門程度。介面原則：每個數字旁有一句白話說明、結論優先、支援手機。

## 一、三層架構：中台 / 前端 / 後端

**中台是唯一向外部來源抓資料的地方**，前端和後端都跟中台要。兩邊要的是同一份原始資料，各自抓會重複延遲、邏輯分岔。每日同步（`backend/data/`）共用中台的來源模組，直接寫入 market.db。

| 層 | 位置 | 職責 |
|---|---|---|
| 中台 | `backend/data_service/` | FastAPI（port 8001），只回原始資料與已存的掃描結果；記憶體 TTL＋SQLite 快取 |
| 前端 | `frontend/` | Next.js 16、Tailwind v4、shadcn/ui、lightweight-charts，只負責顯示 |
| 後端（計算層） | `backend/indicators/`、`screening/`、`events/`、`api/` | 指標、選股規則、訊號驗證、個股 JSON |

中台的 HTTP 格式是給隊友的穩定介面，改之前先問使用者；清單見 [中台文件](backend/data_service/README.md)。

### 1.1 目錄結構

```text
tw-stock-quant/
├── frontend/                 # Next.js 頁面、元件與 /api Route Handlers
│   └── src/
│       ├── app/
│       ├── components/       # 六層 K 線圖、指標說明與速查卡
│       └── lib/              # 中台 client、Python 子程序、指標判讀與合約型別
├── backend/                  # Python 程式，與前端共用根目錄的 uv 環境
│   ├── api/                  # 個股 JSON、單股篩選與財報查核的指令入口
│   ├── data/                 # market.db 與每日同步、歷史回補（backfill.py）、缺日核對（price_gaps.py）
│   ├── screening/            # 技術面、基本面、籌碼、市場環境的規則與全市場掃描
│   ├── indicators/           # 指標計算（新指標優先用 TA-Lib）
│   ├── events/               # 訊號驗證（事件研究）
│   ├── paper/                # 模擬交易的規則、帳本、每日結算與報表
│   └── data_service/         # FastAPI raw 資料 API
│       ├── main.py
│       ├── sources/          # 每個外部來源一個模組
│       ├── cache.py          # 記憶體 TTL
│       └── store.py          # SQLite 快取（官方年報原件）
├── data/                     # 執行期資料，data/cache.db 保留既有位置（gitignored）
├── tests/                    # 指標數值、離線合約、品質阻擋與資料位置驗證
├── scripts/                  # 本機啟動
├── docs/                     # MAINTAINERS.md、reference/
├── .github/workflows/        # CI 與 self-hosted runner 部署
├── Dockerfile
├── docker-compose.yaml
└── pyproject.toml / uv.lock
```

### 1.2 資料流

瀏覽器向 Next.js 的 `/api` 請求資料。部分 Route Handler 直接代理中台 HTTP API；
個股 K 線與基本面研究則由 `frontend/src/lib/run-python.ts` 在前端容器以 `uv run python -m backend.api.…`
啟動 Python 模組，向中台要 raw 資料，用 `backend.indicators` 計算後透過 stdout 回傳 JSON。

- **K 線與指標** ✅：個股 JSON 含 `sma20`／`sma60`、`rsi`、`macd`、`kd`、`atr14`、均量與型態（TA-Lib，只回最近 5 根）；
  圖表六個 pane 依序是 K 線與 SMA、成交量、RSI、MACD、KD、ATR；速查與圖表使用同一份計算序列。
  中台回 `stale_adjust:true` 時 wrapper 在計算前停止，Route Handler 回 503，前端隱藏舊資料並自動重試。
- **股票清單與市場別** ✅：`backend.data.universe` 優先讀 `data/market.db`（由證交所 ISIN 清單同步），
  沒有資料時退回 twstock 本機快照並記 warning（`universe_source()` 回報實際來源）；上市 `.TW`、上櫃 `.TWO`，
  K 線、前收盤、基本面、分時與 SQLite 鍵共用同一解析，未知代碼在網路抓取前回 404。
- **全市場掃描** ✅：`securities-sync` 每晚更新資料後，依序做基本面、技術面與市場環境掃描，結果存 market.db，由中台 `/screening/*` 與 `/market/context` 提供；籌碼訊號在查詢時計算。單股技術篩選另有 CLI `backend.api.screen_stock`。
- **單股基本面** 🟡：中台取 FinMind 原始財報，附上交易所與官方年報的數字供自動核對，再由 `backend.api.screen_fundamental` 計算。整體 `passed` 保持 null，因為來源沒有全面驗證。見 [基本面計算](docs/reference/fundamental-screening.md)。
- **使用者設定** ✅：`lib/settings.ts` 定義選項，每項存一個瀏覽器 cookie，由伺服器端讀取後輸出畫面；設定是蓋在目前頁面上的視窗（`components/settings-dialog.tsx`），不是獨立頁面；不進資料庫，掃描門檻不開放調整。
- **管理頁** ✅：`/admin` 用 `ADMIN_PASSWORD` 登入，登入狀態是簽章過的 cookie，存 7 天，換密碼就全部失效；連錯 5 次鎖 1 分鐘。頁面在伺服器端確認登入後才向中台 `/admin/status` 要資料，只能看，不能操作。資料參考書也在裡面。
- **模擬交易** 🟡：`backend/paper/` 用假錢照真實規則買賣，資料放獨立的 `data/paper.db`。盤中引擎（`paper-engine` 服務）、帳本、每日結算（引擎在收盤後算暫定成績，隔天開盤前用官方收盤價校正）與管理者介面 `/admin/paper` 已完成；agent 透過 `/mcp` 的工具下單（`backend/paper/agent.py`，只能操作 AI 帳戶），固定時間自動執行還沒做。見 [模擬交易計畫](docs/reference/paper-trading.md)。
- **AI agent 接口** ✅：`/mcp`（`frontend/src/app/mcp/route.ts`）是無狀態的 MCP 接口，用 `MCP_TOKEN` 驗證，沒設定就回 404，少於 32 字元拒絕服務。不能設定標頭的用戶端（ChatGPT）把金鑰放在網址 `/mcp/<金鑰>`。server 用 Tailscale Funnel 只把 `/mcp` 以 HTTPS 公開（設定在 server 的 `~/stock-tunnel`，不在 repo）。看盤工具唯讀；只有模擬交易工具能寫入，而且只有 `/mcp` 開啟。工具定義在 `lib/mcp-server.ts`，網頁聊天共用但拿不到模擬交易工具（本機 CLI 走 `/mcp?readonly=1`）。不做「錯幾次就鎖住」：金鑰夠長就猜不出來，鎖住反而讓外人能把使用者擋在外面。放在前端是因為它已經串好中台與計算層，也是唯一對外的服務。測試：網站執行時跑 `MCP_TOKEN=… node scripts/check-mcp.mjs [網址]`。
- **網頁聊天** 🟡：預設可以用，`.env` 設 `AI_CHAT=off` 整個關閉；每個瀏覽器到設定裡自己打開。沒加密的連線（http 且不是本機）拒收 API key。設定裡選供應商（`lib/ai-providers.ts`）或本機 CLI。API key 存在瀏覽器的 httpOnly cookie，由 `/api/chat` 呼叫：Claude 用官方 SDK，其他家與本機模型用 Vercel AI SDK（`lib/ai-other.ts`）。模型清單直接問供應商，不寫死；網址不開放自訂，避免伺服器被指使去連內部網路。CLI 則由瀏覽器直接連本機的 `scripts/agent-bridge.mjs`（`GET /agents` 回報裝了哪些；Windows 由設定頁的「尋找」透過 `install.cmd` 登記的 `tw-stock-chat:` 連結啟動，30 分鐘沒用就結束），所以網站在 Docker 或 server 都能用。兩邊回同樣的逐行 JSON（`lib/chat.ts`）。轉接程式只聽 127.0.0.1，檢查 Origin 與 Host，並關掉 CLI 的內建工具。測試：`node scripts/check-chat.mjs`。
- **自選股** ✅：存瀏覽器 localStorage（單機），可在設定裡下載與匯入；多裝置同步成為實際需求時再評估後端保存。

### 1.3 部署

同一個 Docker image 跑四個服務：前端、中台、`securities-sync`、`paper-engine`（模擬交易）。`securities-sync` 在啟動時與每天台北 02:00 同步資料並掃描全市場。
只對外開放前端（預設 `127.0.0.1:3000`），SQLite 放在 `stock-data` volume。main 通過 CI 後由 self-hosted runner 部署。
操作步驟見 [維護文件](docs/MAINTAINERS.md)。

## 二、四層篩選架構

依序是總體環境、基本面、籌碼面、技術面。四層目前各自完成掃描或判斷，⬜ 還沒合成一個總分。

### 第一層：總體環境 ✅ — 現在適合操作嗎？

| 指標 | 觀察什麼 | 影響 |
|------|----------|------|
| 景氣燈號（國發會） | 紅燈=過熱、藍燈=衰退、綠燈=正常 | 只顯示、不列入判斷：歷史上藍燈之後反而較常上漲 |
| 美債 10Y 殖利率 | 快速走升代表資金成本增加 | 成長股估值承壓，減少高本益比標的 |
| USD/TWD 匯率 | 外資匯率收益影響進出意願 | 台幣大幅貶值時，外資容易撤出 |
| 市場廣度（站上季線比例） | 多數股票在漲 vs 只有少數在漲 | 廣度萎縮是行情末段警訊 |

> USD/TWD 特別重要：台積電、聯發科收入以美元計價，USD/TWD 每動 1 元，台積電季 EPS 差約 0.3–0.5 元；USD 走強時外資傾向撤出新興市場。

**判斷結果**：✅ 由 `backend/screening/market_context.py` 以加權指數季線加四個風險訊號判斷多頭／盤整／空頭，規則與試算見 [市場環境判斷](docs/reference/market-context.md)。目前只顯示；⬜ 各狀態對應的持股比例待綜合評分時決定。

### 第二層：基本面初篩 🟡 — 這家公司值得研究嗎？

**硬性門檻（不符合就排除）**：ROE > 12%；近 4 季 EPS 均為正；月營收近 3 個月 YoY > 0%；Piotroski F-score ≥ 6。
✅ 四項研究門檻已有純計算（`backend/screening/fundamental.py`）；缺值與品質限制下結果保持 null。

**加分項（提高排名）**：月營收 YoY > 10%；FCF 轉換率 > 80%；殖利率 > 4%；Altman Z-score > 2.99。
⬜ FCF 轉換率與 Altman Z-score 尚未實作，口徑待定。

### 第三層：籌碼面確認 🟡 — 有大戶在買嗎？

| 籌碼訊號 | 意義 | 操作含義 |
|----------|------|----------|
| 外資連續買超 5 日以上 | 外資認同 | 加分 |
| 投信連續買超（月底前） | 基金建倉 | 加分，特別是季報前 |
| 外資 + 投信同步買 | 法人齊買 | 強力加分 |
| 融資餘額大幅攀升 | 借錢買股的人變多 | 只供觀察，不扣分 |
| 融券大增 | 有人放空 | 注意，但回補也會拉升 |

**排除條件**：融資餘額佔流通股本 > 5%（過度散戶化，籌碼不穩定）。

✅ 訊號由 `backend/screening/chip.py` 計算，顯示在每日選股頁，尚未用來排除股票。五年資料驗證後，法人買進的效果太小、不夠付成本，融資大增也沒有比較差，所以評分時不應給高權重（見 [訊號驗證](docs/reference/event-study.md)）。

### 第四層：技術面擇時 🟡 — 什麼時候進？什麼時候出？

**買進**：✅ 均線、MACD、動能、量能四項都要符合，規則見 [技術篩選規格](docs/reference/technical-screening.md)。五年資料驗證看不出效果（見 [訊號驗證](docs/reference/event-study.md)），只當作找股票的起點。

**賣出**：✅ 推薦過的股票收盤跌破 20 日均線。⬜ 其他條件尚未實作（觸發任一）：
- 止損（優先）：跌破進場價 7%；跌破 20MA 且放量；ATR 停損（進場價 − 2×ATR）
- 獲利出場：RSI > 75 且回頭；MACD 死叉且放量；月營收連 3 個月 YoY 轉負

### 輸出 🟡

✅ `backend/screening/recommend.py` 每天凌晨產生一份推薦，存 `recommendations`（一天一列，保留歷史）：買進是技術面與基本面都合格、依技術分數排序；賣出是推薦過的股票收盤跌破 20 日均線。推薦和帳戶無關；每日選股頁、`rule` 帳戶與 AI（`get_recommendations`）讀同一份，買多少與停損由帳戶決定。規則見 [每日推薦](docs/reference/technical-screening.md#每日推薦)。

⬜ 綜合評分、配置比例（預計用 `pyportfolioopt`）與 Telegram 推播。

## 三、資料儲存與資料表

`data/market.db` 是永久資料，`data/cache.db` 是可重建的快取。每列記來源與抓取時間；單位寫進欄位名；NULL＝未知、0＝真的零；週月 K 與指標即時計算，不另存。五檔、分時、分鐘 K 只放記憶體。

| 資料 | 說明 |
|---|---|
| SQLite `data/cache.db`：`official_filings`（ticker, year, sha256, fetched_at, valid, raw） | 官方年度財報原件與 SHA 版本，24 小時快取 |
| SQLite `data/market.db`：`securities`（ticker, name, isin, market, sec_type, industry, isin_listed_on, active, first_seen_on, last_seen_on, source, fetched_at） | **永久資料**（與可重建的 cache.db 分開）。證交所 ISIN 上市／上櫃清單（不含權證）；下市不刪列，`active=0`＋`last_seen_on` 表示「自該日起不在清單上」 |
| `securities_changes`（ticker, field, old_value, new_value, detected_on, source） | 名稱／ISIN／市場／類型／產業／上市日變動與 active 轉換的歷史 |
| `fetch_log`（source, endpoint, started_at, finished_at, status, row_count, error） | 每次同步抓取結果（ok／empty／error），失敗時不改動其他表 |
| `daily_prices_raw`（ticker, trade_date, open／high／low／close_cents, volume_shares, turnover_twd, trades, source, fetched_at） | 官方未還原日行情（TWSE `MI_INDEX`、TPEx `dailyQuotes`，不含權證），由 `backend/data/daily_prices_sync.py` 寫入；價格為 0.01 元整數，NULL＝當日無成交價。每次補最近 14 天，更早的用 `--from` 回補。用於訊號驗證與缺日核對 |
| `daily_prices_adjusted`（ticker, trade_date, open／high／low／close_cents, volume_shares） | Fugle 還原日 K，看該股時抓（`sources/adjusted.py`），全部普通股另由 `backend/data/adjusted_prices_sync.py` 每日更新近一年；同一檔永遠只有單一還原基準，除權息後整檔替換。日／週／月 K 與指標都讀這張，最早 2008-01 |
| `adjusted_history`（ticker, covered_from, fetched_at） | 每檔已抓到多早、上次核對尾端的時間（10 分鐘內不重查） |
| `announcements`（ticker, spoken_at, title, detail, clause, occurred_on, source, fetched_at） | 上市櫃重大訊息，由 `backend/data/announcements_sync.py` 每日存最近一天 |
| `monthly_revenue`（ticker, month, revenue, absent_at, first_seen_at, prior_year_revenue） | 上市櫃月營收、官方表列的去年當月營收與首次出現的區間，更正另存一列；`backend/data/monthly_revenue_sync.py` 每日抓最新一個月 |
| `revenue_history`（ticker, month, revenue, fetched_at） | FinMind 的月營收歷史，供訊號驗證，也補基本面掃描缺的月份；由 `backend/data/revenue_history.py` 與每日同步最後的 `fundamental_history` 寫入，和官方數字的 `monthly_revenue` 分開 |
| `report_uploads`（ticker, period, kind, filename, note, uploaded_at, fetched_at） | 財報電子檔上傳時間，看個股時抓（`sources/report_uploads.py`），全市場用 `backend/data/report_uploads_sync.py` 手動回補；缺漏用 `backend/data/completeness.py` 查 |
| `technical_scan`（ticker, as_of, status, passed, score, close_cents, volume_shares, rules, reason, scanned_at） | 最近一次全市場技術掃描，每次整表替換；`backend/screening/scan.py` 寫入，`/screening/technical` 讀取 |
| `financial_summaries`（ticker, period, 損益與現金流累計、期末餘額, fetched_at） | 交易所 OpenAPI 的每季財報，`backend/data/financials_sync.py` 每日更新最新一季；現金流由基本面掃描向 FinMind 補 |
| `filing_facts`（ticker, year, facts, fetched_at） | 年報解析出的長債與是否發行普通股，只有會影響 F-score 是否過關的公司才查 |
| `fundamental_scan`（ticker, status, period, rules, scanned_at） | 最近一次全市場基本面掃描，每次整表替換 |
| `chip_daily`（ticker, trade_date, foreign／trust／dealer_net, margin_balance, short_balance, fetched_at） | 每日法人買賣超（股）與融資融券餘額（張），`backend/data/chip_sync.py`；每次補最近 14 天，更早用 `--from` |
| `daily_valuation`（ticker, trade_date, pe, pb, dividend_yield） | 每日本益比、淨值比、殖利率，`backend/data/valuation_sync.py` 從交易所整批寫入；NULL＝不計算 |
| `big_holders`（ticker, as_of, ratio, fetched_at）、`issued_shares`（ticker, shares, fetched_at） | 每週千張大戶比例（官方只給最新一週，漏掉補不回來）與最新發行股數 |
| `market_context`（trade_date, taiex, ma60, 四項風險讀值, raw_state, state, computed_at） | 每日市場環境，每次整表重算近一年 |
| `securities-sync` 服務（`backend/data/securities_sync.py`） | docker-compose 內於啟動時與每天台北 02:00 同步；任一市場抓取或解析失敗、某市場零股票列、或單市場將下架超過 5% 皆整批中止 |
| 記憶體 TTL 快取（`cache.py`） | 五檔／分時／指數 30 秒、K 線 60 秒、基本面 1800 秒 |
| 人工核對 JSON（`fundamental_references.json`、`fundamental_supplements.json`） | 公告參考值與官方財報補充，不覆寫 raw |

## 四、真實 vs mock 資料對照

**mock 絕對不能看起來像真的**——本系統產出投資決策，錯誤數據是安全問題。判斷標準：yfinance／twstock 免金鑰拿得到的就接真的，拿不到的用 mock 佔位但型別合約先定好。具體做法見 [NOTES.md](NOTES.md#資料誠實三條規則)。改動下表時，一併更新來源總表 `frontend/src/app/admin/docs/page.tsx`；單一數字的白話說明在 `frontend/src/lib/help.ts`，滑過名稱顯示。

| 資料 | 狀態 | 來源 / 等什麼 |
|------|------|--------------|
| 加權指數、櫃買指數 | ✅ 真實 | 中台 ← Fugle 指數報價（`IX0001`／`IX0043`） |
| 國際指數 | ✅ 真實 | yfinance `^DJI`／`^IXIC`／`^N225`／`000001.SS` |
| 個股／大盤分時走勢（今日 1 分 K） | ✅ 真實 | 中台 ← Fugle 日內 1 分 K（加權指數 `IX0001`） |
| 個股 K 線（7 種週期） | ✅ 真實 | 中台 ← Fugle；日／週／月為還原價，分鐘線未還原 |
| 個股 PE／PB／殖利率／發行股數 | ✅ 真實 | 中台 ← 證交所／櫃買中心整批資料 |
| 市值、52 週高低 | ✅ 真實 | 官方股數 × Fugle 收盤；Fugle 統計 |
| 近四季 EPS | ✅ 真實計算 | 交易所收盤 ÷ 本益比；上櫃或虧損用 FinMind 歸母淨利 ÷ 發行股數 |
| 分析師目標價 | ✅ 真實 | yfinance `Ticker.info` |
| 產業別、上市／上櫃 | ✅ 真實 | market.db（證交所 ISIN 清單），無資料時退回 twstock 本地查表 |
| 五檔報價 | ✅ 真實 | 中台 ← Fugle 日內報價（盤前或鎖漲跌停時單側可能是空陣列） |
| 漲跌停價 | ✅ 真實 | 中台 ← Fugle 個股資料（交易所數字） |
| K 線型態辨識 | ✅ 真實計算 | `backend/indicators/pattern.py` 用 TA-Lib 辨識晨星／黃昏星／錘子線／上吊線／吞噬，只回最近 5 根；沒有訊號時回空陣列 |
| 股利紀錄 | ✅ 真實 | FinMind 實際配發＋交易所已決議方案（`sources/dividends.py`） |
| 月營收／三張財報原始資料 | 🟡 真實，前端月營收已換真 | FinMind fundamentals 入口＋計算層；部分年度 F-score 輸入由官方財報人工核對，非全市場自動更新 |
| USD/TWD、美債 10Y | ✅ 真實 | 中台 ← yfinance 日收盤（`sources/market_daily.py`，下同） |
| 景氣燈號、市場廣度、三大法人 | ✅ 真實 | 國發會開放資料、證交所盤後資料 |
| 個股籌碼（法人／融資券／大戶） | ✅ 真實 | FinMind、集保結算所（`sources/chip.py`） |
| 台指期貨、外資未平倉 | ✅ 真實 | 期交所 OpenAPI 盤後資料，非即時 |
| 排行榜（類股／成交值／漲跌幅） | ✅ 真實 | 證交所＋櫃買中心同日收盤；類股並列個股平均與官方指數 |
| 公司重大訊息 | ✅ 真實 | market.db `announcements` |
| 新聞（個股／大盤） | ✅ 真實 | FinMind 媒體新聞；中央社財經 RSS |
| 操作強度 | ⬜ 未提供 | 判斷規則未定義 |
| 市場環境（`/api/market/context`） | ✅ 真實 | 每天凌晨計算，只供顯示 |
| 全市場技術掃描（中台 `/screening/technical`） | ✅ 真實 | `technical-v1` 每天凌晨掃描全部普通股；只有技術條件，驗證後看不出效果 |
| 全市場基本面掃描（中台 `/screening/fundamental`） | ✅ 真實 | 四項門檻，數字取自交易所 OpenAPI；金融業不適用 F-score、不會入選，尚未回測 |
| 每日推薦（`/api/screening`） | ✅ 真實 | 每天凌晨掃描後計算；還沒驗證有效 |
