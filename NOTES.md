# 開發筆記

> 只記「影響架構或未來會忘記原因」的決策、踩坑與慣例，且只留最終狀態，不寫流水帳。
> 規劃架構與真實／mock 對照見 [ARCHITECTURE.md](ARCHITECTURE.md)；進度與待辦見 [todo.md](todo.md)。

## 關鍵決策與原因

| 決策 | 原因 |
|------|------|
| 不用 FinLab | 付費，要完全自控 |
| 推播用 Telegram Bot | LINE Notify 已於 2025 停止服務 |
| 籌碼面用 FinMind | TWSE 官方 API 格式散，FinMind 整合好（免費 600 req/hr） |
| 事件研究自建（`statsmodels`+`scipy`） | PyPI 無現成台股套件，約 100 行 |
| Dashboard 用 Next.js（非 Streamlit） | 目標使用者是一般大眾，需手機支援與視覺公信力 |
| Docker Compose＋self-hosted runner 部署 | 同一 Node＋Python image 分別跑前端與中台，main CI 通過後部署指定 SHA；取代早期 Vercel／Railway／Render 規劃，設定見 [MAINTAINERS.md](docs/MAINTAINERS.md) |
| 資料中台獨立成 `backend/data_service/`（FastAPI） | 前後端都要 raw 資料；隊友需要穩定的 HTTP contract，不該讀 Next.js 內部細節 |
| 快取持久化選 SQLite 不選 Parquet | 每日補 K 棒、除權息覆寫都是逐列 upsert，SQLite 天生支援；Parquet 一次寫整檔不適合快取，降級為未來回測匯出格式（2026-07-23） |
| 指標共用入口在 `backend/indicators/`，個股 wrapper 在 `backend/api/get_stock_data.py` | 個股頁與未來批次掃描共用計算，JSON 組裝不混入資料中台 |
| 深色主題寫死 `<html className="dark">`，不用 next-themes | 本來就沒有亮色 variant、沒有 toggle UI；系統偏好偵測整套用不到 |
| 選股表排序手刻 `useState`，不裝 TanStack Table | 只有 3 欄要排序；表格複雜度提高再換 |
| 正式排程用 GitHub Actions，APScheduler 僅本機測試 | 雲端免費、電腦關著也能跑 |
| Route Handler 用 `uv run python` 不用系統 `python3` | Windows PATH 的 `python3` 會解析到 Store stub 靜默失敗；順帶讓前後端共用同一個 `.venv`，TA-Lib 兩邊都可用（2026-09-20） |
| Phase 維持水平順序推進（1→2→…→6），不改成先跑通最小管線 | 2026-09-22 討論後決定；Phase 3 回測是隊友範圍，跳過而非重排 |
| PTT 情緒分析直接呼叫 Claude API | 不跑本地 NLP 模型 |
| 圖表漲跌色與文字漲跌色不統一 | `--stock-up/--stock-down` 是圖表用色（#EF5350/#26A69A），文字用的 `text-red-400`/`text-emerald-400` 依 WCAG 對比度實測選定；硬統一會破壞無障礙合規。只集中重複的圖表色碼（`frontend/src/lib/chart-colors.ts`），兩邊都註記區別 |
| 證券清單存永久庫 `data/market.db`，不放 `cache.db`；用 `active`＋`last_seen_on`，不存下市日；同步有 5% 安全閥（2026-11） | cache.db 是可重建的行情快取，market.db 是不能隨手刪的永久資料（變動歷史 `securities_changes`、`fetch_log`）。ISIN 清單只列現存證券，沒有下市日，所以只能記「最後一次在清單上」；`isin_listed_on` 也不一定是首次掛牌日。頁面壞掉或改版時（某市場零股票列、或單市場一次下架超過 5%）整批中止、不寫任何資料，只記 `fetch_log` error，避免誤把全市場標成下市 |
| 單股技術篩選只放 Python／CLI，不新增 HTTP endpoint、不替換 `/api/screening` | technical-v1 權重是實驗設定，分數不代表勝率；中台 contract 改動需先問使用者 |

## API 合約原則（接後端時的關鍵）

1. 前端元件（`*-view.tsx`）只透過 `fetch('/api/...')` 拿資料，不 import mock 物件、不直接呼叫 Python。
2. **Route Handler 回傳的 JSON 形狀＝未來後端 API 的合約**，單一定義來源在 `frontend/src/lib/types.ts`（每個 interface 上方標註「[真實]/[mock]」＋資料來源）。
3. 換資料來源（mock → 真後端）只改 Route Handler 內部，JSON 形狀不變，前端元件零改動。
4. 選股結果（`/api/screening`）**不經過中台**：評分／進場停損／配置% 是計算產出（後端工作範圍），不是中台該抓的 raw 資料。
5. 中台 HTTP contract 是給後端隊友的穩定介面，改 endpoint 或回傳格式前一律先問使用者。中台只回 raw，不算指標。
6. 個股 JSON 合約擴充：新增 `kd`、`atr14`、`stale_adjust`；中台回 `stale_adjust:true` 時 wrapper 只回錯誤與旗標，Route Handler 回 503；成功回應帶 `stale_adjust:false`。

## 資料誠實三條規則

改動 mock 相關畫面時照這個做（2026-07-29 稽核後定案）：

1. **畫面上每個 mock 區塊都要掛視覺標記**，用共用元件 `frontend/src/components/mock-badge.tsx` 的 `<MockNotice>` 橫幅。現在只剩每週選股頁是 mock。
2. **抓不到資料就回 `null`，不要回 `0` 或任何「看起來合法」的預設值**——呼叫端負責顯示成「—」。捏造的 0 比空白危險得多（櫃買指數就是踩過這個坑；`fetch_profile()` 缺值 `0` 也已改 `None`）。
3. **不要生成假的「訊號」或「判斷」**。純數字佔位加標記還能接受，但「錘子線／偏多」這種會被當成建議的假結論一律不做，寧可空白（K 線型態辨識就是為此改成沒訊號回空陣列）。

另：錯誤畫面不要直接渲染後端回傳的錯誤字串（會把技術訊息丟給使用者），一律顯示自己寫的中文提示。

## Python 環境

只有一個：`uv run` 的 `.venv`。中台 `backend/data_service/` 與 Next.js Route Handler 呼叫的 `backend/api/*` **都跑在專案 `.venv`**——`frontend/src/lib/run-python.ts` 用 `execFile("uv", ["run", "python", ...])`，不依賴系統 PATH 上的 `python3`。所以 TA-Lib 兩邊都可用。

- Windows 上 PATH 的 `python3` 常解析到 Microsoft Store 的 app-execution-alias stub，跑起來沒 stdout 也沒錯誤，只讓呼叫端 `JSON.parse` 失敗——不要改回 `python3`。
- pytest 的 `tmp_path` 預設寫 `%TEMP%\pytest-of-<user>`，沙箱／隔離 worktree 用受限身分會被 Windows 拒絕存取。`pyproject.toml` 已用 `addopts = "--basetemp=.pytest_tmp"` 固定放 repo 內（已 gitignore），不要移除；也不要改系統 `TEMP` 來繞。
- twstock 股票代碼表會過期（新掛牌股票查不到名稱／產業別），需要時跑 `uv run python -c "import twstock; twstock.codes.fetch.__update_codes()"` 更新一次。twstock 用 PyPI 版（`>=1.5.1`），原本的本地 editable fork 已刪除。
- 本機啟動：`./scripts/dev.sh` 同時啟動中台＋前端；中台單獨跑 `uv run uvicorn backend.data_service.main:app --reload --port 8001`（`/docs` 有互動文件）。
- 本機預覽避開 Forge 的 3000，使用 3107，指令見 [MAINTAINERS.md](docs/MAINTAINERS.md#本機預覽與重新建置)。
- 呼叫 FinMind 需 token 時本機用 `uv run --env-file .env`；Compose 會把根目錄 `.env` 傳給中台。token 只放 header。

## 資料層踩坑

**行情**
- Yahoo 指數日 K 會漏日或給空值（2026-12-28 日經缺列、上證為 NaN），不可用最近兩根相減算漲跌；用 `history_metadata` 的現價、前收與報價時間。
- K 線 period 的左緣語意（沿用 yfinance，2330 基準實測）：日線＝首根 >= 切點；週線＝含切點那週的週一；月線＝切點後下一個月初（切點是 1 號則含當月）。
- 漲跌停用交易所數字，不自己算 ±10%：ETF 跳動單位不同（0050 會差 0.05 元）、槓桿 ETF 幅度加倍。來源以 99999.95／0.01 表示無漲跌幅限制，回 `no_price_limit: true`；取不到才是 `null` 加 `false`。假日回上一個交易日的限制，看 `limit_date`。2026-12-28 抽 11 檔各類商品，與證交所 MIS 一致。
- RSI 用 Wilder's smoothing（種子＝前 14 根簡單平均，之後遞迴平滑），簡單移動平均會與 TradingView／券商對不上。資料不足一個 window 時退回中性值 50，不可 `IndexError`。
- 除權息重抓失敗回 `stale_adjust`：K 棒原封不動、把核對時間設為過期，下次請求會重新偵測，跨重啟有效。重抓結果缺任何已存日期也算失敗。
- `ttl_cache` 以固定 64 把分段鎖合併同 key 請求，最多保存 256 筆，不同 key 碰撞時可能串行。
- 市場資料與歷史 K 快取不提交；`data/cache.db*`、`data/raw/` 皆 gitignored。
- 同一支腳本遇到「已處理的已知錯誤」（如查無代碼）要 `sys.exit(0)` 並印 JSON，因為 `run-python.ts` 的 `execFile` 遇非 0 exit code 會丟掉 stdout。

**股票清單**
- `backend/data/universe.py` 優先讀 `data/market.db`（`securities_sync` 從證交所 ISIN 清單同步），沒有資料才退回已安裝的 twstock 代碼表（快照，曾為上市 1045、上櫃 880；2026-11-13 與 ISIN 清單逐筆比對，上市缺 15 檔、上櫃缺 24 檔），退回時記一次 warning。
- 創新板在 ISIN 清單是獨立區段，市場別寫「上市臺灣創新板」。它是普通股，納入股票清單與搜尋；原本漏掉 31 檔，是拿營收表交叉比對才發現。
- 名稱以 ISIN 清單為準。2026-12-29 和交易所公司基本資料（`t187ap03_L`、`mopsfin_t187ap03_O`）逐檔比對 1,998 家：市場別全部一致；清單多出的 3 家是當天剛掛牌，基本資料多出的 10 家都是存託憑證（DR）。
- 13 家簡稱不同，清單的名稱都和交易所行情相同。10 家只是縮寫長短，3489 森寶（長耀地產）與 6474 華豫寧（維夫拉克控股）推測是公司已改名、交易簡稱還沒換，4527 則是用字不同。簡稱換掉後每日同步會自動更新並記進 `securities_changes`。
- ETF／權證／特別股不進選股清單，但已知 ETF 等直接查詢保留；未知或不支援市場回 HTTP 404，不猜上市櫃別。舊的錯誤後綴快取不自動刪除或挪用。

**Fugle 還原日 K（`daily_prices_adjusted`）**
- 冷門股少數日子只缺開盤價（2024 年 1～2 月有 18 檔），高低收都有。以收盤價代替並記 warning；其他欄位缺值仍整段拒收。
- 2008 年以前的除權息完全沒還原（2330／2317／1101／2412 實測 2006、2007 皆無任何還原），所以歷史起點固定 2008-01-01，不可往前放寬。
- 不還原現金增資；價格至小數 2 位。2330 自 2008 年起的還原比例與 Yahoo 一致，且沒有 Yahoo 的缺日（2025-08-01）與假交易日（2026-10-23）。其他股票只抽查近半年。
- 單次查詢須短於一年；查無資料回 404；超過 60 次／分鐘回 429。第一次看某檔的月 K「全部」約用 20 次，全市場掃描不能直接走這條路。
- 除權息隔天所有舊價格都會變，新舊混寫就會出現假跳空。所以每次先比對最近幾根，不同就整檔重抓、單一 transaction 替換。
- 今天這根來自日內報價（量只含整股、以張計，乘 1000）。報價參考價與最後收盤差超過一檔時，代表歷史還沒還原，當天不接今日 K，標 `cache_only`。

**Fugle 分鐘 K（`sources/minute.py`）**
- 來源不還原，加 `adjusted=true` 也沒用；30／60 分線跨過除權息日會有跳空，該段均線、RSI、MACD 會失真。
- 只含整股，單位是張；全日量約為官方日成交股數的 88%～99%（差在零股、盤後、鉅額）。
- 沒成交的分鐘沒有 K 棒，不是缺資料。暫緩收盤的股票實際收在 13:33，來源仍標 13:30（2026-11-12 的 2734、2941），棒時間不可當精確成交時間。
- 歷史自 2023-05-23 起隨時可查，所以不落地；需要回測分鐘線時再建表。
- 2330／6488／0050／2734 各 11 個交易日，開高低收與官方日行情全部一致。Yahoo 分鐘線會漏掉 13:30 收盤競價。
- 五檔與今日 K 棒共用同一份報價快取，不多花額度。2026-12-28 盤後 4 檔與 twstock（證交所 MIS）價量完全一致；盤中、試撮與市價委託（價格 0）尚未實測。
- 分時平盤線用當日參考價，不是昨收，除權息日兩者不同。指數沒有參考價與均價，它的 `volume` 是成交金額（元）。
- 證交所每 5 秒指數統計的 09:00:00 那一列是前一日收盤，不是開盤價；拿它彙整第一根 K 會錯。

**重大訊息（`announcements`）**
- 交易所每日批次只有最近一天，錯過就拿不到內文；觀測站可按日期查全市場標題（實測可到 2016 年），所以標題以觀測站為準、內文能補就補。
- 兩個來源的換行與罕用字寫法不同（`⼈` 或 `&#12040;`），標題要先還原編碼並合併空白，否則同一則會存成兩列。2026-12-28 上市 169 則兩邊完全一致。
- 交易所批次的發言時間會去掉開頭的 0，`70002` 是 07:00:02。

**月營收公布日（`monthly_revenue`）**
- 官方沒有逐公司的公布時間：開放資料只有整批出表日，重大訊息只有約 40 家會另發營收公告。所以每天抓觀測站營收彙總表，記下「上次還沒有、這次出現」的區間。漏抓的日子補不回來，只會讓區間變寬。
- 回測只能用 `first_seen_at` 之後的數字，用營收月份或 `absent_at` 會偷看未來。`absent_at` 是空值的列是第一次抓就有，`first_seen_at` 只是抓取時間，不是公布日。
- 歷史彙總頁只列目前仍上市櫃的公司：2026-12-29 抓 2016 年 3 月共 1,613 家，沒有任何一家是之後才下市櫃的。直接拿來回測會有存活者偏差，成績會偏好。
- 彙總表分國內與國外（KY 股）兩頁，只抓一頁會少約 120 家。剛從興櫃轉上市櫃的公司，較早月份會在轉板後才出現，區間反映的是轉板時間。

**全市場籌碼**
- 法人與融資融券用證交所、櫃買中心每日整批（一天 4 頁），歷史可回補；個股籌碼分頁仍用 FinMind。千張大戶只有最新一週，所以每天同步時一起存。
- 櫃買法人表的欄名全是「買賣超股數」，只能靠位置取值，因此每列都用三大法人合計驗算。法人表只列當天有買賣的股票，沒列到等於零。
- 融資占比用官方發行股數計算。試過用融資限額（法規是股本的 25%）反推，1,742 家中有 182 家誤差超過 2%，不可用。

**全市場基本面掃描**
- 觀測站彙總表（`ajax_t163sb04`／`05`／`20`）一頁就有一個市場一季的全部公司，全市場 8 個期別只要 48 次請求。逐檔查 FinMind 要約 8,000 次，免費額度得跑十幾小時。
- 各產業的表頭名稱不同（例如「本期淨利」與「本期稅後淨利」），欄名對照在 `financials_sync.REPORTS`；「--」是沒有數字，不是零。
- 還在申報期（期末後 120 天內）的季度每天重抓，之後不再更新；更晚的重編不會反映，回測前要注意。

**年報核對**
- 2026-12-29 拿 21 家 2025 年報比兩個年度，356 個數字有 342 個直接相符，不符的都有原因，不是 FinMind 抄錯：前一年度重編（2734、1409）、EPS 依最新股數追溯調整（所以只比申報年度）、毛利口徑不同。
- FinMind 的毛利是調整聯屬公司已／未實現損益後的數字，對應年報的 `GrossProfitLossFromOperations`，不是 `ifrs-full:GrossProfit`（1303、4743 實測）。

**財報上傳時間（`report_uploads`）**
- 證交所文件清單只顯示每個檔案的現行上傳時間。同檔名重傳會蓋掉舊時間，例如 2067 的 2026 年第三季顯示 11/23，已不是第一次上傳。重編則另列一個檔案（類別帶「重編」）。所以每次看到的版本都存一列。
- 上傳時間不是首次公開時間：環球晶 2026 年第二季的董事會重大訊息是 08-04，檔案 08-07 才上傳。回測用上傳時間偏保守，不會偷看未來；但 FinMind 給的是現行數字，有重編時要以 `restated_at` 之後才算可用。
- 金控（例如 2881）預設先回子公司選單，要帶 `check2858=Y`。
- 約 55 秒內只能查 12 次，和間隔無關；超過會回「查詢過量，請稍後再查詢!」，要當成錯誤，不能當成公司沒有財報。全市場回補遇到時等 45 秒再試同一家。

**大盤、籌碼與新聞**
- 每項各自帶資料日期，取不到就空著，不拿別天的湊；期貨價差只在期貨與現貨同一天時才算。
- 證交所 `MI_INDEX` 不帶日期會回最近交易日，一次就有指數、漲跌家數、成交統計與全部個股。漲跌欄是 `X` 代表不比價（除權息等），櫃買中心則直接寫「除息」，排行與類股平均都排除。
- FinMind 新聞時間沒寫時區，實際是 UTC（2026-12-29 比對 6 家媒體原文都差 8 小時）。免費方案一次只給一天。
- 操作強度沒有定義規則，不顯示結論。

**指標計算**
- 指標一律用比畫面更早的歷史計算，最後才裁成顯示區間（日 K 多 330 天、週 K 多 1,750 天、月 K 用全部、分鐘 K 多 0～75 天）。原本只用所選區間，同一天的 MACD 柱會因切換區間正負反轉。約 220 根後起點的影響小於顯示精度；日 K 選 330 天，是因為 1 個月區間加上去仍在 Fugle 單次查詢一年內。
- 無法計算就回 null，不用中性值代替。KD 在近 9 根完全沒波動時填 50，會在價格沒變時算出假金叉。
- 現價旁的漲跌固定是「成交價減交易所當日參考價」，和 K 線週期無關；相對前一根的漲跌另放 `bar_change`。

**估值與股本（`sources/valuation.py`）**
- 殖利率用交易所口徑：前一年度已公告的現金股利加盈餘配股 ÷ 收盤價。Yahoo 會推估未來股利，2330 同日為 1.23% 對官方 1.04%，兩者不可混用。
- 估值網站端點不帶日期會回最新一日，並附財報季度；TWSE OpenAPI 的 `BWIBBU_ALL` 較慢更新，也沒有財報季度。
- 近四季 EPS 不可直接加總四季 EPS：配股後會高估（5314 加總 3.57、交易所 0.88）。用歸母淨利 ÷ 目前發行股數，12 檔中有獲利的 11 檔，9 檔與交易所差 1% 內；2881（11%）、1101（3%）因沒扣特別股股利而偏高，所以上市有獲利時改用收盤 ÷ 本益比還原。
- 存託憑證（DR）的「發行股數」是海外原股股數、資本額是外幣，不可乘台灣股價算市值。
- 市值只算普通股。Fugle 的 52 週高低是未還原的盤中價。

**官方日行情（`daily_prices_raw`）**
- 未還原價遇除權息會出現假跌，只能當原始紀錄，不可直接拿去算指標或報酬率。
- 含零股、盤後定價與鉅額交易，成交量會大於只算整股的來源。只有零股成交的股票會「有量無價」，價格存 NULL。
- 交易日當天抓的資料可能缺盤後與鉅額，隔天會重抓；`fetched_at` 晚於 `trade_date` 才算定案並略過。
- `fetch_log` 的 `empty` 代表官方回覆查無資料，可能是休市，也可能是當天尚未公布。
- 上櫃行情約九成是權證，以「6 碼且 7 開頭」排除（2026-10-01 逐筆核對，無誤刪）。

**基本面（FinMind 與官方財報）**
- 月營收 `date` 與所屬月不同；`create_time` 是 FinMind 入庫日而非正式公告日，報表期末也不是公告日，所以 `end_date` 不能當歷史回測的「當時可知資料」保證。
- 單季損益與累計現金流不能直接混算；科目必須以資料表區分（如 `EquityAttributableToOwnersOfParent` 在損益表是歸母淨利）。
- 保留 0／負值／null 與 UTC 抓取時間；錯誤明確回 404／422／502／503／504，失敗不快取、不補 mock。每次只查一類資料。
- 損益表用交易所整批累計核對營收、淨利、歸母淨利，不比 EPS（各季股數不同，相加本來就不等於累計）。2026 Q3 抽 36 家：淨利全部一致，營收只有 6208 不符。資產負債表比期末總資產、權益、流動資產、流動負債，抽 33 家全部一致；權益比的是含非控制權益的總計。
- 月營收核對近三個月與各自的去年同月，共 6 個月份。最新月份用交易所整批，其餘用 `monthly_revenue` 的 `revenue` 與 `prior_year_revenue`（同一張官方表列的去年當月營收，已重編時是新數字，所以不用回補歷史月份）。2026-12-29 抽 40 家共 240 筆，231 筆相符；不符的 9 筆是 2851、2881、2816 的去年同月，三家都有保險業務，推測是 2026 年適用新保險會計準則後官方重編（原因未查證）。這種情況年增率兩邊口徑不同，故意擋下不判定。
- 股利的官方決議金額和 FinMind 金額不同是正常的：FinMind 是除權息時依實際股數調整後的每股金額（5314 決議 0.2 元、實際 0.0485 元），不可當成資料錯誤。FinMind 的 `date` 是基準日、晚於除息日，查詢迄日要放到未來才拿得到即將除息的紀錄。
- 現金流量沒有官方整批資料，改用 MOPS 合併年報核對全年營業現金流，一份年報含兩個年度，正好是 F-score 要的。每份約 1～2 MB，存 `cache.db`，24 小時內不重抓；全市場掃描不可走這條路。11 家抽樣 20 筆全部一致。
- 銀行、金控的稅後淨利在 FinMind 是 `IncomeAfterTax`，一般公司是 `IncomeAfterTaxes`，由 `FIELD_ALIASES` 對應。
- ROE 口徑固定為四季合併淨利／期初期末平均合併權益，不混歸母口徑；EPS 分季判斷不加總；營收 YoY 保留三個所屬月與去年同月本值。
- 年報缺「應付公司債」這一列時，只有非流動負債各大項加總等於合計才當作零。租賃例外：金額小的公司會併入「其他非流動負債」，加總仍相符（6488），所以缺列一律未知。自動結果與三家人工核對共 6 筆完全相同。
- F-score 採完整前兩年度，九項輸入齊備才回總分，缺長債或普通股發行時不湊分；長債＝非流動公司債＋長期借款＋非流動租賃（排除流動部分與非借款負債），普通股發行看年報股本變動的逐列原因，不看淨變動（21 家兩年度 42 組的明細加總都等於期末減期初）；增資、可轉債轉換、員工配股都算發行。一般產業版本不套金融業。
- 人工核對補充（`fundamental_supplements.json`）逐筆保留來源 SHA、頁碼與核對日期；新資料不改寫舊日期；未補年度的股票不沿用。原始 XBRL 缺值不自動改零。
- 品質結果只有 `can_screen:false`（已知落後／差異／缺值）或 `null`（尚未全面驗證），**永不回 true**；整體與各 rule.passed 保持 null，不宣稱完成已驗證候選清單。
- 公告自動追蹤只支援 2330／2409／6488／3481 的官方近期來源（每類最多兩份季業績摘要／四筆月營收，近期頁不保證歷史或月報連續完整）；環球晶聯合新聞須在正文確認 GWC 6488，不混用 SAS 5483；3481 用官方 EN/ir 新聞 API 首頁；每頁讀取上限 4,000,000 bytes、逾時 5 秒；僅納入公告日不晚於查詢截止日者。其他股票仍 unsupported。
- 2330 業績摘要（尚未經董事會通過）與完整核閱財報以 `source_kind` 區分；來源只有 Q2 時最新期別條件暫不判定。
- 依指定的 clsung/tw-stock-agent 核對實際程式的結論：它只提供行情／公司基本資料與技術分析，沒有可核對財報的工具，不能當財報來源。
- 詳細資料差異、來源與待查項目見 [基本面資料核對](docs/reference/fundamental-data-review.md)；計算規格見 [基本面計算](docs/reference/fundamental-screening.md)。

**技術篩選（technical-v1）**
- 權重固定為趨勢 30／MACD 25／動能 25／量能 15／當根偏多型態 5，前四項必須全過，分數不代表勝率；金叉比較相鄰兩根。
- CLI 保守排除台北日期的當日 K（含已收盤情況），輸出實際 `as_of`，不冒充今日訊號；資料不足、異常或還原失敗回 null 分數及原因。規則見 [技術篩選規格](docs/reference/technical-screening.md)。

## 前端慣例與踩坑

**色彩**
- **紅漲綠跌**（台股慣例，與美股相反）：所有「代表漲跌方向」的顏色——K 線、成交量柱、MACD 柱、漲跌文字、法人買賣超、多空橫幅、SignalBadge——漲／多頭=紅、跌／空頭=綠（token：`--stock-up` 紅／`--stock-down` 綠）。非方向性顏色（RSI 門檻線、景氣燈號五色、amber 警示）不套這條。
- 說明文字用語意 token `text-muted-foreground`（對比 6.9:1），**不要**寫 raw `text-zinc-500`（只有 3.7:1，WCAG AA 不過）。
- 強調色是藍（`--primary`=sky-700，`--ring` 與 `--sidebar-primary`=sky-400）。原本用 emerald，但綠色同時代表下跌，容易誤讀；紅綠只留給漲跌，黃只留給提醒。
- 字級寫 rem 不寫 px（例如 `text-[0.8125rem]`）：設定頁的「文字大小：大」是放大 `html` 的字級，px 不會跟著變。
- 一個數字一張 `StatCard`，圖表、表格、清單用 `Panel`，兩者共用 `surface` 質感（`globals.css`）。屋主試過「數字合併成一排加分隔線」的版本，不喜歡，不要改回去。專有名詞的說明用 `Term`，滑過或點按都能看。
- 使用者設定存 cookie 而不是 localStorage：伺服器輸出第一個畫面就能套用，不會先閃預設值。

**互動與無障礙**
- 使用者反覆點的控制項至少 44×44px（`h-11`）：代碼搜尋、週期／區間 ToggleGroup、sidebar 收合鈕。
- icon-only 按鈕加 `aria-label`；輸入框用 `<label htmlFor>`；可排序表頭加動態 `aria-sort`。
- 日期時間一律用 `lib/utils.ts` 的 `formatDateTime`／`formatTimeShort`／`formatDate`，不要直接 `toLocaleString("zh-TW")`（預設 12 小時制帶上午／下午、不補零）。
- 依 ticker 抓資料的元件要有 AbortController；非背景刷新的 fetch 一開始就清空 `data`，避免切換代碼時殘留上一支股票資料；背景自動刷新不清空（避免閃爍），並保留 K 線可視區間。
- 所有 fetch 都檢查 `res.ok` 並有錯誤畫面。

**shadcn/ui 4.12（底層 @base-ui，非 Radix）**
- ToggleGroup：`value` 是 `string[]`、單選是 `multiple={false}`（無 `type="single"`）、選中樣式用 `aria-pressed:` 前綴（無 `data-[state=on]:`）。

**lightweight-charts v5**
- 單一 chart 多 pane：`chart.addSeries(Series, opts, paneIndex)`＋`chart.panes()[i].setHeight()`，crosshair 自動同步。
- 標記用 `createSeriesMarkers(series, markers)`（不是舊版 `series.setMarkers`）。
- 時間軸一律以 **UTC** 顯示：分鐘線用「假 UTC」技巧 `calendar.timegm(ts.timetuple())`（把台北壁鐘時間欄位當 UTC 算 epoch），顯示出來才是台北時間。日／週／月線用日期字串不受影響。圖表以外要把這種 epoch 轉成文字時一律用 `formatWallClockEpoch`（UTC 解碼），用 `new Date()` 本地格式化會多 8 小時。
- 縮放下限用 `lib/chart-zoom-bound.ts` 的 `boundChartZoom()` 依資料筆數動態算 `minBarSpacing`（不能寫死常數）＋`fixLeftEdge`／`fixRightEdge`。

**開發環境**
- Turbopack persistent cache（Next 16.1+ 預設開）：dev 時出現詭異 hydration 警告且 overlay 帶 `(stale)` 標籤 → 是快取跟編輯中程式碼對不上，`pkill -f "next dev"` + `rm -rf .next` 重開即可，不要在程式碼裡找 bug。
- recharts `Pie` 要加 `isAnimationActive={false}`，否則 headless 截圖驗證會拍到動畫第一格（空圖）。
- 環境沒有 `chromium-cli`：驗證用 scratchpad `npm install playwright --no-save`（`~/.cache/ms-playwright` 已有 Chromium），不進專案 `package.json`。

## 部署與流程備忘

- main 設有 branch protection ruleset：改 main 一律走 PR（禁直接 push）、禁 force-push、禁刪除，不強制 review。日常流程＝branch → push → PR → merge。
- 分支 push 只跑 CI；合併 main 後通過 CI 才部署到 server，不能以本機驗證代替部署成功紀錄。
- 正式環境排除 research／dev 依賴，本機 `uv sync` 仍裝原有工具。Docker 的 SQLite volume 與既有 API、port、容器名稱維持原樣。
- 設定與驗收見 [MAINTAINERS.md](docs/MAINTAINERS.md)；中台 endpoint 見 [中台文件](backend/data_service/README.md)。

## 領域速查

台股費率、漲跌停與慣例見 [taiwan-market-notes](docs/reference/taiwan-market-notes.md)。回測必含交易成本：手續費買賣各 0.1425%、賣出證交稅 0.3%（ETF 0.1%）。
