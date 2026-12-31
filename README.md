# 台股分析

繁體中文 | [English](README.en.md)

個人用的台灣股市（上市、上櫃）看股與選股網站。可以看個股的走勢、技術指標、基本面、籌碼與新聞，每天凌晨自動掃描全市場，列出符合條件的股票。

> **免責聲明**：本專案僅供個人學習與研究，不構成任何投資建議。

## 功能

| 狀態 | 內容 |
|---|---|
| ✅ 可以用 | 市場總覽、個股分析、自選股、每週選股（技術面、基本面、籌碼）、設定、管理 |
| 🟡 示範資料 | 每週選股頁最下方的「評分與投組配置」，畫面上有標示 |
| ⬜ 還沒做 | 綜合評分、投組配置、Telegram 推播 |
| 隊友負責 | 策略回測 |

左下角的「管理」要輸入密碼，裡面有同步狀態、抓取紀錄，以及列出資料來源與更新頻率的「資料參考書」。每個數字的意思，滑過或點一下有虛線的名稱就會出現。密碼設在 `.env` 的 `ADMIN_PASSWORD`。目前進度見 [todo.md](todo.md)。

## 安裝

這個專案只提供程式與選股策略，不提供資料。每個人在自己的電腦執行，用自己的金鑰抓資料。

**Windows**

1. 安裝 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)，並申請免費的 [Fugle 金鑰](https://developer.fugle.tw)（必要）與 [FinMind 金鑰](https://finmindtrade.com)（建議）。
2. 下載專案：`git clone https://github.com/usio0108/tw-stock-quant.git`，或在 GitHub 按 Code → Download ZIP 並解壓縮。
3. 雙擊 `install.cmd`，照畫面貼上金鑰。

之後用 `stop.cmd` 停止、`update.cmd` 更新，資料都會保留。

**完整步驟看[使用手冊](docs/manual.md)**：Mac 與 Linux 安裝、第一次要等多久、更新、在網站裡問 AI、接到 Claude 或 ChatGPT、常見問題。

- **不要執行 `docker compose down -v`，它會刪掉全部歷史資料。**
- 金鑰存在 `.env`，不要傳給別人，也不要把網站開放給別人看：Fugle 與 FinMind 不允許轉散布資料。

### 開發

要改程式時才需要。另外安裝 [uv](https://docs.astral.sh/uv/)、Python 3.12 以上、Node.js 22：

```bash
uv sync
npm --prefix frontend ci
./scripts/dev.sh
```

這只啟動網站與中台，不會每日同步，所以選股名單是空的。按 Ctrl+C 結束。

合併到 `main` 並通過測試後，會自動部署到 server。部署與歷史資料回補見 [維護文件](docs/MAINTAINERS.md)。

## 用 AI 查資料

| 在哪裡用 | 怎麼接 |
|---|---|
| 網站裡的「問 AI」 | 左下角「設定 → AI agent」，用自己的 API key、本機模型，或雙擊 `chat.cmd` 接上已登入的 Claude Code、Codex |
| Claude Code、Codex、Claude、ChatGPT | 自己把網站的 MCP 接口 `/mcp` 加進去 |

步驟見[使用手冊](docs/manual.md#4-在網站裡問-ai)。看盤與選股的工具全部唯讀；只有外部連線能操作 AI 模擬帳戶，那是假錢，不會真的下單。

## 怎麼運作

| 部分 | 位置 | 做什麼 |
|---|---|---|
| 中台 | `backend/data_service/` | 唯一向外抓資料的地方，只給原始資料 |
| 計算 | `backend/indicators/`、`backend/screening/`、`backend/events/` | 算指標、選股、驗證訊號有沒有用 |
| 每日同步 | `backend/data/` | 每天凌晨 02:00 更新資料庫並掃描全市場 |
| 前端 | `frontend/` | Next.js 網站，只負責顯示 |

## 資料來源

| 來源 | 用途 |
|---|---|
| Fugle | K 線、分時、即時報價、五檔、漲跌停價 |
| 證交所、櫃買中心（OpenAPI 與網站）、公開資訊觀測站 | 官方日行情、法人與融資、月營收、財報、重大訊息 |
| [FinMind](https://finmind.github.io/) | 個股財報、籌碼、股利、新聞 |
| Yahoo 股市（yfinance） | 國際指數、匯率、美債、分析師目標價 |
| 國發會、期交所、集保結算所、中央社 | 景氣燈號、期貨、千張大戶、財經新聞 |

多數來源限制資料再散布，資料庫不要公開或轉給別人。

## 其他文件

| 想知道 | 看這份 |
|---|---|
| 怎麼安裝、更新、接上 AI | [manual.md](docs/manual.md) |
| 網站怎麼挑股票、有沒有用（白話） | [strategy.md](docs/strategy.md) |
| 做到哪、接下來做什麼 | [todo.md](todo.md) |
| 技術選股規則 | [technical-screening.md](docs/reference/technical-screening.md) |
| 基本面選股規則 | [fundamental-screening.md](docs/reference/fundamental-screening.md) |
| 多頭、盤整、空頭怎麼判斷 | [market-context.md](docs/reference/market-context.md) |
| 選股訊號過去有沒有用 | [event-study.md](docs/reference/event-study.md) |
| 台股名詞速查 | [taiwan-market-notes.md](docs/reference/taiwan-market-notes.md) |
| 系統架構、資料表 | [ARCHITECTURE.md](ARCHITECTURE.md) |
| 踩過的坑、決策原因 | [NOTES.md](NOTES.md) |
| 中台 API | [data_service/README.md](backend/data_service/README.md) |

## 授權

[MIT](LICENSE)

圖表使用 [TradingView](https://www.tradingview.com/) 的 Lightweight Charts™（Apache 2.0，Copyright © TradingView, Inc.）。
