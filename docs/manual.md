# 使用手冊

從安裝到接上 AI，照順序做就能用。只想看盤和選股的話，做完第 1 到 3 節就夠了。

1. [安裝](#1-安裝)
2. [第一次使用](#2-第一次使用)
3. [平常的操作](#3-平常的操作)
4. [在網站裡問 AI](#4-在網站裡問-ai)
5. [在網站外面的 AI 使用](#5-在網站外面的-ai-使用)
6. [遇到問題](#6-遇到問題)

## 1. 安裝

這個專案只提供程式與選股策略，不提供資料。你用自己的金鑰抓資料，存在自己的電腦。

### 先準備

| 項目 | 需要嗎 | 說明 |
|---|---|---|
| [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) | 必要 | 執行網站用。裝完可能要重新開機 |
| [Fugle 金鑰](https://developer.fugle.tw) | 必要，免費 | 沒有的話看不到個股 K 線，沒有技術面名單，模擬交易不會動 |
| [FinMind 金鑰](https://finmindtrade.com) | 建議，免費 | 沒有的話，第一次補財報會從約 9 小時變成約 16 小時 |
| [Git](https://git-scm.com/downloads/win) | 建議 | 有 Git 才能用 `update.cmd` 更新 |

### Windows

1. 下載專案。有 Git 就執行 `git clone https://github.com/usio0108/tw-stock-quant.git`；沒有就在 GitHub 按 Code → Download ZIP，再解壓縮。
2. 打開資料夾，雙擊 `install.cmd`。
3. 照畫面貼上 Fugle 與 FinMind 金鑰。它會當場測試金鑰能不能用。
4. 等它建立網站，第一次約 5 到 10 分鐘，不要關掉視窗。
5. 它會問要不要開模擬交易帳戶。這是假錢，不會真的下單，想看策略表現就選 Y。
6. 完成後會自動打開網站，並顯示管理頁密碼。

Windows 跳出安全性警告時，可以先用記事本打開 `install.cmd` 和 `scripts/windows.ps1`，看過內容再決定。

`install.cmd` 可以重複執行。已經填好的設定不會被改掉，資料也不會被刪除。

### Mac、Linux

需要 Git 與 [Docker](https://docs.docker.com/get-docker/)。

```bash
git clone https://github.com/usio0108/tw-stock-quant.git
cd tw-stock-quant
cp .env.example .env
```

打開 `.env`，刪掉需要的項目前面的 `#` 並填值：

| 名稱 | 填什麼 |
|---|---|
| `FUGLE_API_KEY` | Fugle 金鑰，必填 |
| `FINMIND_TOKEN` | FinMind 金鑰 |
| `ADMIN_PASSWORD` | 自己取一組管理頁密碼，至少 12 個英文字母與數字 |
| `MCP_TOKEN` | 給 AI 連線用，執行 `openssl rand -hex 32` 產生 |

啟動：

```bash
docker compose -p tw-stock-quant up -d --build --wait
```

打開 http://localhost:3000 。要開模擬交易帳戶，再執行：

```bash
docker compose -p tw-stock-quant exec paper-engine python -m backend.paper.accounts open rule
docker compose -p tw-stock-quant exec paper-engine python -m backend.paper.accounts open benchmark
```

## 2. 第一次使用

安裝完會自動開始抓資料，電腦要開著，不要睡眠：

| 內容 | 什麼時候能用 |
|---|---|
| 市場總覽、個股分析、自選股 | 馬上 |
| 籌碼名單 | 約 10 分鐘 |
| 技術面名單、中期環境 | 約 1 小時 |
| 基本面名單 | 約 9 小時，沒有 FinMind 金鑰約 16 小時 |

補財報會在凌晨 1 點暫停，隔天接著補，不用手動處理。之後每天凌晨 02:00 自動更新。

想看進度，按左下角「管理」，輸入管理頁密碼。忘記密碼時，用記事本打開專案資料夾的 `.env`，看 `ADMIN_PASSWORD` 那一行。

每個數字的意思，滑過或點一下有虛線的名稱就會出現。

## 3. 平常的操作

| 想做什麼 | Windows | Mac、Linux |
|---|---|---|
| 啟動 | 雙擊 `install.cmd` | `docker compose -p tw-stock-quant up -d --wait` |
| 停止，資料會保留 | 雙擊 `stop.cmd` | `docker compose -p tw-stock-quant stop` |
| 更新 | 雙擊 `update.cmd` | `git pull --ff-only`，再執行第 1 節的啟動指令 |

- 有新版時，網站最上方會提醒，不會自動更新。
- 用 ZIP 安裝的不能用 `update.cmd`。請重新下載並解壓縮，把舊資料夾的 `.env` 複製過去，再執行 `install.cmd`，資料會保留。
- 模擬交易有掛單時，建議收盤後再更新，更新期間不會撮合，也不會停損。

**不要執行 `docker compose down -v`，它會刪掉全部歷史資料與模擬交易紀錄。**

**不要把 `.env` 傳給別人，也不要把網站開放給別人看。** Fugle 與 FinMind 不允許轉散布資料。

## 4. 在網站裡問 AI

打開後，每一頁右下角會出現「問 AI」，可以問「2330 符合選股條件嗎」「今天哪些類股最強」。AI 只能查網站的資料，不能下單，也不能改設定。

到左下角「設定 → AI agent」，選一種：

| 方式 | 需要什麼 | 費用 |
|---|---|---|
| API key | 那一家的 API key | 按用量付費，和 ChatGPT、Claude 的月費訂閱分開 |
| 本機模型 | 電腦跑得動 Ollama 或 LM Studio | 免費，資料不離開電腦 |
| 本機 CLI | 已經安裝並登入 Claude Code 或 Codex | 算在你登入的帳號 |

### 用 API key

1. 「用什麼回答」選「API／本機模型」。
2. 選供應商：Claude、OpenAI、Gemini、Grok、DeepSeek 或 OpenRouter。
3. 按畫面上的連結建立 key，貼上後按「儲存」。
4. 選模型，看到「已連上」就可以用了。

key 只存在你的瀏覽器。用 `http://` 從別台電腦連進來時沒有加密，網站會拒絕儲存 key；請用 `http://localhost` 或 HTTPS 打開。

### 用本機模型

1. 啟動 Ollama 或 LM Studio，下載一個支援 tools 的模型，context 設 32768 以上。
2. 「用什麼回答」選「API／本機模型」，供應商選 Ollama 或 LM Studio。

在 Linux 上，Ollama 要設 `OLLAMA_HOST=0.0.0.0` 網站才連得到。這會讓同一個網路的人也連得到，請用防火牆擋住外部。

### 用 Claude Code 或 Codex

1. 安裝 [Node.js 22](https://nodejs.org) 以上，以及 [Claude Code](https://code.claude.com/docs/en/setup) 或 [Codex](https://developers.openai.com/codex/cli)，並先在終端機執行一次完成登入。Windows 要用官方安裝程式，用 npm 裝的不能用。
2. 到「設定 → AI agent」，「用什麼回答」選「本機 CLI」，按「尋找」。
3. 瀏覽器問要不要開啟、能不能連到這台裝置時，都選允許。設定頁會列出找到的 CLI，選一個就能用。

- 網站看不到你電腦裝了什麼，所以「尋找」會在背景啟動一個小程式幫忙。它只回應你的網站，30 分鐘沒用就自己結束；之後聊天連不到時，再按一次「尋找」。
- Mac 與 Linux 沒辦法用按鈕啟動，先在專案資料夾執行 `node scripts/agent-bridge.mjs`，再按「尋找」。
- 網站要用 `http://localhost` 打開，不要用 `http://127.0.0.1`。手機不能用這個方式。
- CLI 的讀檔與執行指令功能會關閉，只能查這個網站的資料。
- 網站不在這台電腦上時，先把這台電腦 `.env` 的 `MCP_TOKEN` 改成和網站相同，再執行一次 `chat.cmd 網址`，例如 `chat.cmd http://localhost:3000`。
- Anthropic 沒有明確說明訂閱帳號能不能這樣使用，請先確認[使用條款](https://code.claude.com/docs/en/legal-and-compliance)。

## 5. 在網站外面的 AI 使用

第 4 節的設定只對網站裡的聊天有效。這裡的指令在「設定 → AI agent」最下面也有，網址會自動填好。想在 Claude Code、Codex、Claude 或 ChatGPT 裡直接查資料，要自己把網站的 MCP 接口加進去。

需要兩樣東西：

- **網址**：網站網址後面加 `/mcp`，例如 `http://localhost:3000/mcp`。
- **金鑰**：`.env` 裡 `MCP_TOKEN=` 後面那一串。`install.cmd` 已經幫你產生。

### 同一台電腦的 Claude Code、Codex

把「你的金鑰」換成自己的，執行一次就好：

```bash
claude mcp add --scope user --transport http tw-stock http://localhost:3000/mcp --header "Authorization: Bearer 你的金鑰"
codex mcp add tw-stock --url http://localhost:3000/mcp/你的金鑰
```

之後直接問「用 tw-stock 查台積電最近的籌碼」。

### Claude、ChatGPT 的網頁與手機 App

它們從雲端連過來，連不到你電腦上的 `localhost`，所以要先有公開的 HTTPS 網址。以下用免費的 [Tailscale](https://tailscale.com/download) 只公開 `/mcp`，網站的其他頁面不會公開。

1. 在執行網站的電腦安裝 Tailscale 並登入。
2. 執行下面這行。網站不是用 3000 埠時，換成你的：

   ```bash
   tailscale funnel --bg --https=443 --set-path=/mcp http://127.0.0.1:3000/mcp
   ```

   第一次會給一個連結，打開後同意啟用 Funnel 與 HTTPS，再執行一次。
3. 執行 `tailscale funnel status`，會看到 `https://電腦名稱.xxxx.ts.net`。電腦名稱會出現在公開的憑證紀錄，不想公開就先在 Tailscale 後台改名。
4. 確認其他頁面沒有公開：用瀏覽器打開 `https://電腦名稱.xxxx.ts.net/admin`，應該打不開。
5. 加到你的 AI：

| AI | 在哪裡加 | 網址 | 驗證 |
|---|---|---|---|
| Claude | 設定 → 連接器 → 新增自訂連接器 | `https://電腦名稱.xxxx.ts.net/mcp` | 標頭 `Authorization`，值 `Bearer 你的金鑰` |
| ChatGPT | 新增自訂 MCP 伺服器；有些方案沒有這個功能 | `https://電腦名稱.xxxx.ts.net/mcp/你的金鑰` | 無 |

電腦關機或睡眠時就連不到。要停止公開，執行 `tailscale funnel --https=443 --set-path=/mcp off`。

### 能查什麼

股票搜尋、股價與技術指標、基本面、籌碼、股利、重大訊息與新聞、選股名單、大盤、排行榜，以及某檔為什麼沒進名單、選股規則過去有沒有用。

也能看模擬交易的帳戶與盤中行情。想讓 AI 操作假錢帳戶，直接跟它說，例如「幫我開一個模擬帳戶，叫動能，買進站上月線且法人連買的股票，跌破月線就賣，停損 8%」。最多 6 個，策略開戶後不能改。說「關閉動能這個帳戶」就會停用，紀錄會保留。這些都不會碰到真錢。

### 注意安全

- **金鑰等於密碼。** 放了金鑰的網址也一樣，不要截圖或貼給別人。
- 外流時換一組：編輯 `.env` 的 `MCP_TOKEN`（至少 32 個字元），再執行 `install.cmd`。舊金鑰會失效，已經加好的 AI 也要改成新的。
- AI 查到的資料會送到它的公司。

## 6. 遇到問題

| 狀況 | 怎麼做 |
|---|---|
| `install.cmd` 說 Docker 沒有啟動 | 打開 Docker Desktop，等它顯示執行中，再執行一次 |
| 網址不是 3000 | 3000 被其他程式使用時，會自動換一個，以安裝完成時顯示的為準 |
| 個股沒有 K 線 | Fugle 金鑰沒填或失效。改 `.env` 的 `FUGLE_API_KEY` 後，再執行 `install.cmd` |
| 選股名單是空的 | 第一次還在抓資料，到管理頁看進度 |
| 設定頁找不到 CLI | 再執行一次 `install.cmd`，並確認有安裝 Node.js、網站是用 `http://localhost` 打開 |
| 聊天說 CLI 沒有回答 | 在終端機執行一次 `claude` 或 `codex`，確認已經登入 |
| 外部 AI 回 401 | 金鑰不對，或 `Bearer` 後面少了空格 |
| 外部 AI 回 404 | 網址少了 `/mcp`，或 `.env` 沒有 `MCP_TOKEN` |
| 外部 AI 回 503 | `MCP_TOKEN` 少於 32 個字元，請換一組 |
