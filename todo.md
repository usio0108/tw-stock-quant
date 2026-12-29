# 待辦

> 現況以本檔為準：上半是目前階段計畫，下半是任務清單。規劃架構見 [ARCHITECTURE.md](ARCHITECTURE.md)，決策與踩坑見 [NOTES.md](NOTES.md)。
> 分工（2026-07-23 與隊友確認）：隊友 branch 只做**回測系統**；技術指標、選股評分、投組優化歸本專案。

## 目前階段計畫

Dashboard 建皮（Step 0–5）已全部完成；目前在自建計算層（指標 → 評分 → 優化）。Phase 維持水平順序推進 1→2→…→6（2026-09-22 決定）。

| Phase | 內容（對應四層框架） | 狀態 |
|-------|---------------------|------|
| 1 資料管線 | 中台快取持久化、股票清單、`yahoo_symbol()`、FinMind 原始資料入口 ✅；批次掃描與頻率控制 ✅ | ✅ |
| 2 技術指標（第四層） | `backend.indicators.add_indicators`、KD／ATR、型態、還原失敗 503 已由 [PR #7](https://github.com/neilyonglu/tw-stock-quant/pull/7) 合併；和 Yahoo 股市逐項比對 ✅ | ✅ |
| 3 策略回測 | 隊友範圍：`backend/strategies/`、`backend/backtest/`，必含交易成本；設計見 [回測系統設計](docs/reference/backtest-design.md)（2026-12-29 定案，先用假資料開發） | 🟡（`feature/data-backtest`） |
| 4 基本面整合（第二層） | FinMind 原始資料、TTM ROE／營收 YoY／F-score、四項研究門檻、前端呈現與全市場合格名單 ✅；FCF／Altman、金融業模型 ⬜ | 🟡 |
| 5 籌碼面與總體環境（第一、三層） | 全市場籌碼訊號 `screening/chip.py`、市場環境 `screening/market_context.py` ✅；依市場環境調整排名與持股併入階段 6 | ✅ |
| 6 選股系統、投組優化與排程 | 單股技術篩選與全市場技術掃描 ✅；綜合評分、`portfolio/optimizer.py`、`alerts/`、GitHub Actions 排程、Telegram 推播 ⬜ | 🟡 |
| 7 因子分析與事件研究 | 籌碼訊號事件研究 `events/study.py` ✅（程式完成，等 5 年歷史補完看結果，見 [訊號驗證](docs/reference/event-study.md)）；技術面訊號、alphalens-reloaded 看 IC/IR ⬜ | 🟡 |
| 8 情緒面（選配） | pytrends 搜尋熱度；PTT 情緒用 Claude API 判斷正負；併入 scorer 低權重 | ⬜ |
| 9 Dashboard 接真資料與部署 | 前端 mock 欄位換真（依賴 Phase 1/4/5/6）；Docker Compose＋self-hosted runner 部署 ✅（見 [維護文件](docs/MAINTAINERS.md)） | 🟡 |

各 Phase 驗收：
- Phase 1：能穩定拿到資料、批次掃描不打爆外部 API（twstock 對 TWSE 每 5 秒最多 3 request，批次要 sleep；FinMind 免費 600 req/hr）。抓取一律經中台，`backend/` 不直打外部來源。
- Phase 3：2330 跑 2020–2025 回測，輸出交易紀錄與績效摘要；optimizer 小心 overfitting；手續費買賣各 0.1425%、賣出證交稅 0.3%（ETF 0.1%）。
- Phase 4：能從全市場篩出基本面合格的候選清單。
- Phase 5：同一支股票在不同總體環境下排名不同（併入階段 6 綜合評分驗收）。
- Phase 6：一行指令輸出本週推薦清單＋配置比例（單股上限 20%），並推播 Telegram。

## 下一個任務

- [ ] **股票資料來源稽核落地**：依 [docs/stock-data-audit.md](docs/stock-data-audit.md) 的盤點與建議逐項處理，並在動手前先確認哪些來源要換、哪些維持（項目做完就從稽核報告刪掉）。
  - [x] S01 股票清單：改用證交所 ISIN 上市／上櫃清單，存 `data/market.db`（`securities`／`securities_changes`／`fetch_log`），`securities-sync` 服務每日更新，無資料時退回 twstock
  - [x] S02a 官方未還原日 K：`daily_prices_raw` 每日同步與按日期回補（`backend/data/daily_prices_sync.py`），尚無畫面或指標讀取
  - [x] S02b 還原日 K（Fugle）存 `daily_prices_adjusted`，週、月 K 由日 K 彙整；K 線、指標與技術篩選已改讀新資料
  - [ ] 部署前在 server 的 `.env` 加 `FUGLE_API_KEY`；部署後用 `backend.data.backfill` 補 5 年歷史（日行情、法人與融資、還原日 K，見 [維護文件](docs/MAINTAINERS.md)），再跑 `backend.data.price_gaps` 做還原日 K 缺日核對（C01）
  - [x] S03 分鐘 K（5／15／30／60 分）改用 Fugle 歷史＋日內行情，未還原、不落地
  - [x] S04 漲跌停改用 Fugle 個股資料的交易所數字，區分「無限制」與「未知」
  - [x] S05 本益比／淨值比／殖利率、發行股數、資本額改用交易所資料，52 週高低改用 Fugle，近四季 EPS 改用交易所口徑；只剩分析師目標價用 Yahoo（無免費官方來源）
  - [x] S06 五檔改用 Fugle 日內報價（與今日 K 棒共用），附來源報價時間與試撮／收盤狀態
  - [x] S07 個股與加權指數分時改用 Fugle，均價用來源數字，平盤用當日參考價
  - [x] S08 加權與櫃買指數改用 Fugle，附來源報價時間；櫃買指數不再空白
  - [x] S09 國際指數沿用 Yahoo，改用報價欄位並標示交易日與盤中／收盤
  - [x] S10 損益表自動和交易所最新一期累計核對（全市場），過期或金額不符會阻擋相關條件；銀行、金控 ROE 可計算
  - [x] S11 資產負債表同樣自動核對總資產、權益、流動資產、流動負債
  - [x] S12 現金流量表和最近一份官方年報核對兩個年度的營業現金流（看哪家才查哪家）
  - [x] S13 月營收自動核對近三個月與各自的去年同月（共 6 個月份）；過期或去年數字重編時，年增率條件暫不判定
  - [x] S14 個股基本面分頁新增股利紀錄：FinMind 實際配發＋交易所已決議方案
  - [x] S15 F-score 長債自動取自官方年報（各項加總等於合計才把缺列當零，租賃除外）
  - [x] S16 重大訊息：`announcements` 表每日同步，可按日期回補標題；個股新聞分頁上半部已接真資料
  - [x] S17 月營收公布日：`monthly_revenue` 表每日記錄首次出現的區間，基本面分頁營收表已加「公布日」；開始記錄前的月份留空
  - [x] S18 財報上傳時間：`report_uploads` 表，看個股時查證交所文件清單並保存版本；基本面分頁四季 EPS 已顯示上傳日與重編日
  - [x] S19 完整性檢查：`backend.data.completeness` 列出每月營收與每季財報缺哪些公司，`report_uploads_sync` 可回補全市場上傳時間；順便補上原本漏掉的 31 檔創新板
  - [x] S20 財報科目核對：損益表、資產負債表另和最近年報的兩個年度核對；新財報一上傳交易所就標「待更新」
  - [x] S21 普通股發行：依年報股本變動明細逐列判斷，F-score 多數一般產業公司可算出總分
  - [x] 股票清單與交易所公司基本資料交叉核對：市場別全部一致、沒有缺公司，名稱維持用 ISIN 清單
  - [ ] 還原日 K 缺日核對（C01）等 server 歷史回補後做
  - [x] C04～C13、R01～R09：指標改用完整歷史計算、缺值不填中性值、今日漲跌與單根漲跌分開、平盤顯示灰色、背景更新失敗時保留舊值並提示
  - [x] R10 日／週／月 K 看到最左邊時自動載入更早的資料，最長到 2008 年

## 現在就可以做（不依賴隊友）

- [x] 全市場技術掃描（2026-12-29）：每日更新全部普通股還原日 K，套用 `technical-v1`，結果顯示在每週選股頁最上方；多因子評分見下一項
- [ ] 選股評分與投組優化（2026-12-29 決定：等回測結果再定權重與停損，Telegram 推播一併順延）；完成後 `/api/screening` mock 換真、`frontend/src/lib/types.ts` 合約對齊
- [x] 前端 mock 換真：三大法人、市場廣度、期貨、排行榜、籌碼、新聞、景氣、匯率（2026-12-29）；只剩 `/api/screening`
- [x] 指標數值和 Yahoo 股市畫面比對（2026-12-29）：KD、均線、RSI 相同，MACD 因輸入價格不同有小差（見 [指標驗證](docs/reference/indicator-review.md)）
- [x] 全市場基本面合格名單（2026-12-29）：每日用觀測站彙總表套用四項門檻，顯示在每週選股頁，並標示技術面也符合的股票
- [x] 全市場籌碼訊號（2026-12-29）：每日同步法人、融資融券、千張大戶與發行股數，在每週選股頁兩份名單旁顯示
- [x] 市場環境（2026-12-29）：多頭／盤整／空頭，顯示在市場總覽與每週選股頁
- [ ] 基本面後續：擴大可靠年度資料來源與自動更新、金融業模型、FCF 轉換率／Altman Z-score；公告自動追蹤目前只支援 2330／2409／6488／3481，Q3 業績摘要已公布但 FinMind 目前僅 Q2，最新期別條件仍暫不判定（見 [基本面資料核對](docs/reference/fundamental-data-review.md)）
- [ ] 本機 CLI agent 問答（2026-12-29 暫緩：網站架在 server，上面沒有 agent CLI；也不做登入與網站內聊天）：把既有的 K 線、技術篩選、基本面查詢包成唯讀 MCP 工具
- [ ] `main.py` 能單獨跑完整選股流程並推播 Telegram（依賴指標＋評分完成）
- [ ] GitHub Actions workflow 骨架：建 `.github/workflows/weekly_scan.yml`

  ```yaml
  name: 每週選股掃描
  on:
    schedule:
      - cron: '0 6 * * 5'   # UTC 06:00 = 台灣時間週五 14:00（收盤後）
    workflow_dispatch:        # 也可手動觸發
  jobs:
    scan:
      runs-on: ubuntu-latest
      steps:
        - uses: actions/checkout@v4
        - uses: astral-sh/setup-uv@v3
        - run: uv sync
        - run: uv run python main.py
          env:
            FINMIND_TOKEN: ${{ secrets.FINMIND_TOKEN }}
            TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
            TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
  ```

- [ ] GitHub repo Settings → Secrets → Actions 新增：`FINMIND_TOKEN`、`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`
- [ ] `backend/alerts/scheduler.py`（Phase 6 建立時）定位為本機測試用，正式排程走 GitHub Actions
- [ ] GitHub Actions 手動觸發驗收（依賴 `main.py` 完整流程）

## 待隊友回測 branch merge（合回 main 時逐項核對）

> 2026-09-22 盤點：remote 上沒有隊友的 branch（只有自己的 `dashboard-ui`、`cache-persistence`、`watchlist-live-refresh`），回測進度不明——先問一下她推到哪裡了。

- [ ] 核對她的 branch 與 `backend/` 的指標／評分／優化模組**沒有重複實作**——有重疊先商量再 merge，不要兩份並存
- [ ] 回測模組接入選股流程（輸入輸出合約對齊；回測結果必含交易成本，費率見 [taiwan-market-notes](docs/reference/taiwan-market-notes.md)）

## 刻意不做（避免範圍無限擴大）

看盤平台常見但暫不跟進：同類股／概念股比較、注意股／處置股清單、社群討論／多空投票、警示燈號標記。另見 [ARCHITECTURE.md](ARCHITECTURE.md#七考量區參考尚未採用2026-10-16) 的考量區（尚未採用）。

## 已完成（摘要，細節在 git 歷史）

- 環境與 Dashboard 建皮：Python 3.12＋uv、TA-Lib、twstock；三頁介面、六層 K 線、7 種週期、個股 Tabs、五檔、選股表與 CSV、響應式（2026-06 ～ 07）；無障礙稽核修正（2026-07-04）。
- 中台拆分（2026-07-01）、前端 Dashboard 併入 main（PR #1，2026-07-22）、中台 SQLite 快取持久化（2026-07-23）。
- 自選股清單／自動刷新／App 風格列表／排行榜示範頁／查無代碼畫面／股票關鍵字搜尋（共用 `ticker-search.tsx`）（2026-07-29，PR #3 合併）。
- 全 repo 稽核（2026-07-29）：修掉三條「假資料看起來像真的」與其餘 11 項（漲跌停、Wilder RSI、白屏防護、race condition、缺值語意、快取加鎖等）；全庫審查與前端審查 FE-01–07 於 2026-10-21 完成。
- Route Handler 改用 `uv run` 執行 Python（2026-09-20）；Python 目錄統一為 `backend/api` 與 `backend/data_service`；PR #6 目錄整理已合併。
- Docker／CI／`tw-stock` runner 部署（PR #5 容器改名已合併，2026-10-13 main run 38337855813 成功）。
- 指標模組（PR #7）：KD／ATR、型態、`stale_adjust` 503／隱藏／恢復，23 項測試與公開算法／參考數值對照。
- 股票清單與 `.TW`／`.TWO` 解析（PR #8）：K 線／分時／基本面／快取鍵共用，31 項測試與兩市場 Docker smoke check。
- 單股技術篩選 technical-v1（PR #9）：55 項測試、2330／6488 真實中台與 Docker CLI 通過。
- 基本面（`feature/fundamental-data`）：中台接入 FinMind 五類原始資料；品質檢查 CLI、TTM ROE／四季 EPS／營收 YoY／F-score 研究計算；官方年度財報批次查證與 SQLite 原件快取；2330／6488／2409／3481 的 2025／2024 年度 F-score 缺項由官方合併財報人工核對補齊；公告自動追蹤四家；個股基本面前端接真實六個月營收／YoY、四季 EPS、ROE、F-score 與資料品質；整體 passed 仍為 null。
