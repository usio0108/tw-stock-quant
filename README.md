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

### Windows：雙擊安裝

1. 安裝 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)，裝完可能要重新開機。
2. 下載專案：有 Git 就用 `git clone https://github.com/usio0108/tw-stock-quant.git`；沒有就在 GitHub 按 Code → Download ZIP 並解壓縮。
3. 雙擊 `install.cmd`，照畫面貼上金鑰。它會測試金鑰、產生密碼、啟動網站，並問你要不要開模擬交易帳戶。

| 金鑰 | 需要嗎 | 沒有的話 |
|---|---|---|
| [Fugle](https://developer.fugle.tw) | 必填，免費 | 看不到個股 K 線，沒有技術面名單，模擬交易不會動 |
| [FinMind](https://finmindtrade.com) | 建議填，免費 | 第一次補財報會從約 9 小時變成約 16 小時 |

- 停止：雙擊 `stop.cmd`，資料會保留。要再啟動就執行 `install.cmd`。
- Windows 跳出安全性警告時，可以先用記事本打開 `install.cmd` 和 `scripts/windows.ps1` 看內容再決定。
- 金鑰存在 `.env`，是你個人的，不要傳給別人，也不要把網站開放給別人看：Fugle 與 FinMind 不允許轉散布資料。

### Mac、Linux

需要 Git 與 [Docker](https://docs.docker.com/get-docker/)。

```bash
git clone https://github.com/usio0108/tw-stock-quant.git
cd tw-stock-quant
cp .env.example .env
```

打開 `.env`，刪掉 `FUGLE_API_KEY` 前面的 `#` 並填入金鑰（[免費申請](https://developer.fugle.tw)）。沒有填的話，看不到個股 K 線，也沒有技術面名單。接著啟動：

```bash
docker compose -p tw-stock-quant up -d --build --wait
```

打開 http://localhost:3000 。

### 第一次啟動

第一次啟動會自動開始抓全市場資料，電腦要保持開機：

| 內容 | 什麼時候能用 |
|---|---|
| 市場總覽、個股分析、自選股 | 馬上 |
| 籌碼名單 | 約 10 分鐘 |
| 技術面名單、中期環境 | 約 1 小時 |
| 基本面名單 | 約 9 小時，沒填 `FINMIND_TOKEN` 約 16 小時（都不含凌晨暫停）。公開來源只給最新一季財報，歷史要向 FinMind 逐檔補，建議先[免費申請](https://finmindtrade.com)金鑰填進 `.env` |

補歷史會在凌晨 1 點暫停，隔天接著補，不用手動處理。之後每天凌晨 02:00 自動更新。進度可以看管理頁，或執行 `docker compose -p tw-stock-quant logs --tail 20 securities-sync`。

資料存在 Docker 的 `stock-data` volume。**不要執行 `docker compose down -v`，它會刪掉全部歷史資料。**

### 更新

網站會定期檢查 GitHub，有新版時在頁面最上方提醒，不會自動更新。更新時資料都會保留：

- **Windows，用 Git 下載的**：雙擊 `update.cmd`。
- **下載 ZIP 的**：重新下載並解壓縮，把舊資料夾的 `.env` 複製過去，再執行 `install.cmd`。
- **Mac、Linux**：`git pull --ff-only`，再執行上面的啟動指令。

模擬交易有掛單時，建議收盤後再更新，更新期間不會撮合。

### 開發

要改程式時才需要。另外安裝 [uv](https://docs.astral.sh/uv/)、Python 3.12 以上、Node.js 22：

```bash
uv sync
npm --prefix frontend ci
./scripts/dev.sh
```

這只啟動網站與中台，不會每日同步，所以選股名單是空的。按 Ctrl+C 結束。

合併到 `main` 並通過測試後，會自動部署到 server。部署與歷史資料回補見 [維護文件](docs/MAINTAINERS.md)。

## 接上自己的 AI agent

網站提供 MCP 接口 `/mcp`，可以在 Claude Code 或 Codex 裡直接問「台積電最近籌碼如何」「今天選股名單有哪些」。AI 用的是你自己的帳號。

1. 用 `openssl rand -hex 32` 產生一組金鑰（至少 32 個字元），填到 `.env` 的 `MCP_TOKEN`，再重新啟動網站。
2. 在自己的電腦設定同一組金鑰：`export MCP_TOKEN=你的金鑰`。
3. 加入接口，網址換成你平常打開網站的網址：

```bash
# Claude Code
claude mcp add --scope user --transport http tw-stock http://localhost:3000/mcp --header "Authorization: Bearer $MCP_TOKEN"

# Codex（每次使用時都要有 MCP_TOKEN 環境變數）
codex mcp add tw-stock --url http://localhost:3000/mcp --bearer-token-env-var MCP_TOKEN
```

ChatGPT 不能設定標頭，網址改填 `https://你的網址/mcp/你的金鑰`，驗證選「無」。這個網址本身就是金鑰，不要截圖或貼給別人；外流時換一組 `MCP_TOKEN`，舊網址就失效。Claude 與 ChatGPT 的聊天從雲端連線，網站要有公開的 HTTPS 網址。

可以查：搜尋股票、股價與技術指標、基本面、籌碼、股利、重大訊息與新聞、選股名單、大盤、排行榜，也能問「台積電為什麼沒進名單」「技術面規則過去有沒有用」。唯一能寫入的是**模擬交易**：開好 AI 帳戶後，agent 可以看帳戶、看盤中行情、送出決策與取消委託。這是假錢，不會真的下單，也不能操作另外兩種自動執行的帳戶；`MCP_TOKEN` 外流時，別人也能操作模擬帳戶。

agent 查到的資料會送到它使用的 AI 服務。每個人請架自己的網站、用自己的資料金鑰，不要把 `MCP_TOKEN` 給別人，因為 Fugle 與 FinMind 禁止轉散布。

### 在網頁上聊天

預設關閉。網站在自己電腦上執行時，在 `.env` 設 `AI_CHAT=on` 並重新啟動，再到「設定 → AI 聊天」選一種，每一頁右下角就會出現「問 AI」：

| 方式 | 需要什麼 | 費用 |
|---|---|---|
| 雲端模型 | 在設定裡選 Claude、OpenAI、Gemini、Grok、DeepSeek 或 OpenRouter，貼上那家的 API key | 按用量付費，和各家的訂閱分開 |
| 本機模型 | 先啟動 Ollama 或 LM Studio，選支援 tools 的模型，context 設 32768 以上 | 免費，資料不離開電腦 |
| 本機 CLI | 電腦要有 Node.js 22 與已登入的 Claude Code 或 Codex，`.env` 填好 `MCP_TOKEN`，並保持 `node scripts/agent-bridge.mjs` 開著 | 算在 CLI 登入的帳號 |

網站用 Docker 執行時，Linux 上的 Ollama 要設 `OLLAMA_HOST=0.0.0.0` 才連得到；這會讓同一個網路的人也連得到，請用防火牆擋住外部。

API key 只存在你的瀏覽器。CLI 的讀檔與執行指令功能會關閉，只能查這個網站的資料。Anthropic 沒有明確說明訂閱帳號能不能這樣用在公開散布的專案，拿給別人用之前請先確認[使用條款](https://code.claude.com/docs/en/legal-and-compliance)。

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
