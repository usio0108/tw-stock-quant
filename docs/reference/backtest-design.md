# 回測系統設計

> 狀態：設計定案（2026-12-29），尚未實作。分支 `feature/data-backtest`。
> 觀念說明見 [回測入門筆記](backtest-basics.md)，怎麼寫策略見 [策略規格使用說明書](strategy-guide.md)；本檔只寫這套系統怎麼做。

## 目標

一套可組合的回測系統：進場、出場條件都是可替換的「積木」，策略用一份 JSON 規格描述，引擎讀規格執行。

最終目標是讓聊天機器人用 tool use 一條龍完成：口語描述 → 規格 JSON → 翻回白話讓使用者確認 → 回測 → 解讀結果。AI 外殼不在這一階段做，但現在的設計要讓它之後能直接接上。這和 `feature/chatstock` 的 ChatStock 計畫是同一套條件層，不各寫一份。

## 已定案的決定

| # | 問題 | 決定 | 原因 |
|---|---|---|---|
| 1 | 策略怎麼描述 | JSON 規格，不寫 Python | AI 填的規格可驗證、可翻回白話確認、不能執行任意程式、同一份規格結果可重現 |
| 2 | 條件怎麼寫 | 只用註冊過的積木，不支援自由算式 | 驗證簡單嚴格，AI 出錯率低；不夠用時新增積木 |
| 3 | 第一批積木 | technical-v1 拆成最小單位，之後再補常用的 | 先能重現網站現有的技術掃描，再擴充 |
| 4 | 引擎範圍 | 一開始就支援多檔股票，第一版只跑一檔 | 之後的投組回測不用重寫引擎 |
| 5 | 資料 | 讀 market.db 結構的資料庫，路徑可指定 | 真資料還沒拿到，先用結構相同的假資料庫，之後換檔即可 |
| 6 | 指標計算 | 一律重用 `backend/indicators/` | 回測、網站掃描、ChatStock 算出同樣的數字 |

## 分層

```
① AI 外殼（之後）     口語 → 規格 → 白話確認 → 呼叫工具 → 解讀結果
        │ tool use
② 工具介面            list_blocks / validate_strategy / describe_strategy / run_backtest
        │
③ 策略規格            格式、驗證、翻成白話               backend/strategies/spec.py
        │
④ 積木庫              名稱、參數範圍、中文說明、計算     backend/strategies/blocks.py
        │
⑤ 引擎                事件驅動策略回測                   backend/backtest/engine.py
        │             向量化訊號統計（之後，沿用 events/study.py）
⑥ 資料                讀日 K 成每檔一個 DataFrame        backend/backtest/data.py
        │
⑦ 結果                摘要、交易紀錄、資金曲線、警告     backend/backtest/report.py
```

每層只依賴下一層，各自可測。這一階段做 ③～⑦，② 先做成 Python 函式加 CLI，① 之後再接。檔名是預定位置，實作時可再調整。

## 積木

### 積木的欄位

| 欄位 | 用途 | 例子 |
|---|---|---|
| `name` | 規格裡用的代號 | `ma_cross_up` |
| `kind` | `signal`（只看行情，進出場都能用）或 `position`（要知道買進資訊，只能出場） | `signal` |
| `params` | 每個參數的型別、預設、上下限 | `window`：整數，預設 20，範圍 2～250 |
| `describe` | 中文白話模板 | 「收盤站上 {window} 日均線」 |
| `compute` | 計算函式 | 輸入日 K，輸出每天 True／False |

`list_blocks` 直接由積木庫產生，給 AI 的工具說明和給人看的文件都從同一個來源出來，不會對不上。

### 第一批：technical-v1 拆成最小單位

| 積木 | 說明 | 參數（預設） | 對應 technical-v1 |
|---|---|---|---|
| `close_above_ma` | 收盤 > N 日均線 | window=20 | 趨勢 |
| `ma_above_ma` | 短均線 > 長均線 | fast=20, slow=60 | 趨勢 |
| `macd_above_zero` | MACD 線 > 0 | — | MACD |
| `macd_cross_up` | MACD 線本根向上穿過訊號線 | — | MACD |
| `rsi_between` | RSI 在區間內（含邊界） | window=14, low=40, high=70 | 動能 |
| `kd_cross_up` | K 本根向上穿過 D | — | 動能 |
| `k_below` | K < 門檻 | value=80 | 動能 |
| `volume_ratio_above` | 本根量 ÷ 前 N 根均量 > 門檻（均量不含本根） | window=5, ratio=1.5 | 量能 |
| `bullish_pattern` | 本根出現偏多 K 線型態 | — | 型態（加分項） |
| `close_below_ma` | 收盤 < N 日均線 | window=20 | 出場用 |
| `max_hold_days` | 持有滿 N 個交易日（`position`） | days=20 | 出場用 |

交叉的定義沿用 technical-v1：前一根「線 ≤ 訊號線」、本根「線 > 訊號線」才算，持續在上方不算新交叉。指標還沒有值的日子（例如前 59 根算不出 60 日均線）一律當不成立。

technical-v1 用這些積木組合起來是：

```json
{"all": [
  {"block": "close_above_ma", "window": 20},
  {"block": "ma_above_ma", "fast": 20, "slow": 60},
  {"any": [{"block": "macd_above_zero"}, {"block": "macd_cross_up"}]},
  {"any": [
    {"block": "rsi_between", "low": 40, "high": 70},
    {"all": [{"block": "kd_cross_up"}, {"block": "k_below", "value": 80}]}
  ]},
  {"block": "volume_ratio_above", "ratio": 1.5}
]}
```

驗收：在同一份資料上，這個組合每天的結果要和 `evaluate_technical` 的 `passed` 一致（後者回資料不足的日子除外）。

### 之後再補（有需要再加）

均線交叉、跌破或突破 N 日高低點、RSI 超買超賣、MACD 死亡交叉、籌碼連買（真資料到了再加），出場的固定比例停損、ATR 停損、停利、移動停利。

## 策略規格

```json
{
  "name": "technical-v1 跌破月線出場",
  "universe": ["2330"],
  "period": {"start": "2020-01-01", "end": "2025-12-31"},
  "entry": { "...": "上面的 technical-v1 組合" },
  "exit": [
    {"block": "close_below_ma", "window": 20}
  ],
  "sizing": {"type": "all_in", "capital": 1000000},
  "execution": {"fill": "next_open"}
}
```

| 欄位 | 規則 |
|---|---|
| `entry` | 條件樹：`all`（全部成立）、`any`（任一成立）、`not`（不成立），可以巢狀；葉節點是 `signal` 積木 |
| `exit` | 清單，任一個先觸發就賣；可用 `signal` 和 `position` 積木 |
| `sizing` | 第一版只有 `all_in`：空手時用全部現金買整張，持股中不加碼 |
| `execution` | 第一版只有 `next_open`：收盤後判斷，隔天開盤成交 |
| 成本 | 不放在規格，固定用台股費率：手續費買賣各 0.1425%，賣出證交稅 0.3% |

驗證會擋下：不存在的積木、參數超出範圍或型別不對、`position` 積木出現在進場、日期顛倒、股票代號不存在。錯誤訊息用中文說明哪一欄錯在哪，讓 AI 能自己修正後重送。

`describe_strategy` 把規格翻成白話，例如：「進場：收盤站上 20 日均線，且 20 日均線在 60 日均線之上，且（MACD 大於 0，或 MACD 剛黃金交叉）…；出場：收盤跌破 20 日均線。」

## 引擎（事件驅動）

每個交易日依序：

1. 用今天開盤價成交昨天收盤後下的單；開盤漲停買不到、跌停賣不掉，留到下一個交易日再試。
2. 用今天收盤價更新帳戶淨值。
3. 檢查條件：持股中看出場條件，空手看進場條件，成立就下單給明天。

`signal` 積木可以先整段向量化算好（每天 True／False），引擎逐日只讀當天的值；`position` 積木在逐日迴圈裡算。這樣兼顧速度和正確性。

實作細節（`backend/backtest/engine.py`）：

| 項目 | 規則 |
|---|---|
| 漲跌停 | 開盤 ≥ 前收 × 1.095 視為買不到，≤ 前收 × 0.905 視為賣不掉（和事件研究相同）；用還原價判斷，相鄰兩天的比例和原始價相同 |
| 順延 | 買不到、賣不掉或停牌的訂單留到下一個有 K 棒的交易日再試 |
| 手續費 | 成交金額 × 0.1425%，無條件捨去到元，最低 20 元 |
| 證交稅 | 賣出金額 × 0.3%，無條件捨去到元（ETF 的 0.1% 第一版不處理） |
| 張數 | 現金扣掉手續費後能買的整張數；一張都買不起就放棄這次訊號 |
| 持有天數 | 買進當天算第 1 天，`max_hold_days` 滿 N 天的收盤下單、隔天開盤賣 |
| 期末 | 仍持股時用最後收盤價算淨值，不扣賣出成本，不計入交易筆數 |
| 一直持有 | 期間第一天開盤用全部資金買整張，同樣的成本規則 |

CLI：`python -m backend.backtest blocks｜check 規格.json｜run 規格.json [--db 路徑] [--out 結果.json]`。範例規格在 `backend/strategies/examples/`。給 AI 的工具函式在 `backend/backtest/tools.py`：`list_blocks`、`validate_strategy`（回白話描述）、`run_backtest`，錯誤一律回 `{"ok": false, "errors": [...]}` 不丟例外。

## 結果格式

| 區塊 | 內容 |
|---|---|
| `spec` | 原始規格和白話描述 |
| `summary` | 總報酬、年化報酬、最大回撤、勝率、盈虧比、交易次數、平均持有天數；同期間一直持有的報酬與回撤 |
| `trades` | 每筆：買進日與價、賣出日與價、股數、成本、損益、報酬率、出場原因（哪塊積木觸發） |
| `equity` | 每日淨值 |
| `warnings` | 程式判斷的風險提示，例如交易少於 30 筆、使用假資料、還原日 K 有存活者偏差、期末仍持股 |
| `data` | 資料庫路徑、實際資料期間、股票數 |

`warnings` 由程式產生，AI 解讀時直接引用，不靠 AI 自己想到風險。

## 假資料

用程式產生和 market.db 結構相同的 `data/market_fake.db`（`securities`、`daily_prices_adjusted`、`daily_prices_raw`），約 50 檔、10 年日 K，含漲跌停與停牌日。兩種模式：

- 純隨機：任何訊號都不該有效，回測出明顯賺錢代表程式有 bug。
- 埋規律：讓指定訊號之後幾天平均多漲，檢查程式抓不抓得到。

## 假資料自我驗證結果（B5，2026-12-29）

`python -m backend.backtest.selfcheck`：50 檔、2016～2025 年假資料（第一年當暖身，回測 2017～2025），範例策略（technical-v1 進場、跌破月線出場）每檔各跑一次，合併所有交易「扣成本前」的報酬。

| 資料 | 交易筆數 | 每筆平均（扣成本前） | t 值 | 策略平均總報酬 | 一直持有平均 | 贏過一直持有 | 判定 |
|---|---|---|---|---|---|---|---|
| 純隨機 | 1,968 | +0.30% | 1.51 | −7.4% | +37.9% | 19／50 檔 | ✅ \|t\| < 2，沒有假的獲利 |
| 埋規律 | 1,609 | +4.61% | 13.35 | +205.7% | +48.3% | 45／50 檔 | ✅ t > 3，抓得到規律 |

解讀：

- 純隨機資料上，每筆平均仍有 +0.3%。這是隨機漫步本身的特性：每天報酬是對數常態，算術平均略大於 0（約為波動率平方的一半），持有約兩週累積起來就是這個量級。和 0 沒有顯著差異，扣掉 0.585% 成本後就是虧損，符合預期。如果回測偷看了未來，這裡會出現明顯的獲利。
- 埋規律資料是在 technical-v1 通過後 5 天每天多漲 0.6%，其他日子平均扣回。策略抓到每筆平均 +4.6%，遠高於隨機資料，代表訊號、下單時間點、出場都有正確連動。
- 這兩組數字只證明程式正確，不代表 technical-v1 在真實市場有效；那要等 B6 真資料。

## 實作順序

分 B1～B7 七個階段，每階段的任務與驗收標準見 [todo.md 回測系統](../../todo.md#回測系統phase-3featuredata-backtest)。
