# 基本面選股規則

四項門檻都要符合：近四季 EPS 為正、ROE > 12%、近三個月營收年增、F-score ≥ 6。還沒有回測驗證，不是買進建議。

- 單股：個股頁的「基本面」，用 FinMind 財報計算，並和官方數字核對。
- 全市場：每日選股頁推薦買進的條件之一，每晚用交易所 OpenAPI 的整批財報掃描。

程式在 `backend/indicators/fundamental.py`（公式）與 `backend/screening/fundamental.py`（門檻）。

## 三項基本條件

| 條件 | 本版定義與限制 |
|---|---|
| 四季 EPS 均 > 0 | 從損益表最後一期往前四個連續曆年季末，基本 EPS 分別判斷，零與負值不符合，不跳缺季、不加總成 TTM EPS |
| ROE > 12% | 近四季合併 IncomeAfterTaxes 合計 ÷ 期初期末平均合併 Equity × 100；需要一年前與本期期末權益且兩者 > 0 |
| 三個月 YoY 均 > 0% | 最近三個連續所屬月，各算 (本月營收 ÷ 去年同月營收 − 1) × 100；去年為零、負值或缺值無法計算，當期零營收為 -100% |

ROE 採 TTM 研究定義，不是單季乘四，也不保證與使用平均季末權益或歸母口徑的平台相同。
公式方向參考 [公開資訊觀測站說明](https://mopsfin.twse.com.tw/terms)，本版另明訂四季與期初期末平均。
不把歸母淨利配合合併總權益，也不混算單季與累計。

## F-score

`piotroski-ifrs-v1` 使用最近已完成年度及前一年度；原始研究見
[Piotroski (2000)，第 7–10 頁](https://www.ivey.uwo.ca/media/3775523/value_investing_the_use_of_historical_financial_statement_information.pdf)。
採四季合併本期淨利合計作年度 NI，是 IFRS 研究映射，不冒稱美國原始資料庫的 extraordinary-items 科目。
年度 CFO 直接取 12 月底累計值，資產負債使用年底快照。九項各一分：

1. NI／期初資產 > 0。
2. CFO／期初資產 > 0。
3. ROA 提高。
4. 同年度 CFO > NI。
5. 長債／期初期末平均資產下降。
6. 年底流動比率提高。
7. 當年沒有發行普通股，需明確事實，不能由空白、股本或股數變化猜測。
8. 年度毛利率提高。
9. 年度營收／期初資產的周轉率提高。

相等不算改善；各項 true／false／null，九項都有資料才回總分。
缺項時 score=null；known_signals 是可算幾項，**不是分數**，不能用小計判定 >= 6。
長債優先用人工核對紀錄，沒有才自動取自最近一份官方合併年報。

長債＝非流動公司債＋非流動長期借款＋非流動租賃負債，不含一年內到期與其他非借款負債。
2330、6488、2409、3481 的 2025／2024 年度由官方合併財報人工核對，數字與出處在 `backend/data/fundamental_supplements.json`；只按股票與年度精確匹配，不沿用到其他年度。
金融、保險、證券及金控不套用這套 F-score。

## 品質與結果

每項條件帶 `value`、`inputs`、`status`、`condition_met`、`passed` 與 `reason`。
value 可保留有品質限制的計算值供檢查，必須一起讀 status／reason。
必要來源落後公告或所用科目／期間有差異時，condition_met=null；
完成舊年度的 F-score 不因最新季度落後就誤判缺少那一年度。
缺資料不補零、不默默換更舊期間；來源錯誤不等於股票不合格。

calculated_unverified 只表示已依公式計算，未全面驗證來源。各 rule.passed 及整體 passed
保持 null，不將未知資料宣告已驗證合格。任一條件未知時 conditions_met=null、status=incomplete；
否則可顯示研究條件合取值，仍非已驗證選股結論。

## 全市場掃描

`backend/screening/fundamental_scan.py` 對全部普通股套用同樣四項門檻，結果存 `fundamental_scan`，供[每日推薦](technical-screening.md#每日推薦)使用。單股研究用 FinMind，全市場改用交易所 OpenAPI 的整批財報（`t187ap06`、`t187ap07`），因為一頁就有整個市場，逐檔查 FinMind 要約 8,000 次請求。

- 彙總表沒有現金流量表，年度現金流向 FinMind 逐檔查。
- 損益是年初起累計，單季由相鄰兩季相減。
- 四季獲利看單季歸母淨利是否大於零，正負和每股盈餘相同。不拿累計每股盈餘相減，因為各季股數不同。
- ROE、營收年增率與 F-score 使用和單股相同的純函式。
- 彙總表沒有長債與發行普通股兩項，F-score 先用可能的最低與最高分判斷。最低已達 6 分就通過，最高不到 6 分就不通過；其他三項都過、只差這兩項時才下載年報。
- 申報期限已過卻還沒有資料、缺數字或金融業一律是 `unknown`，不當成不合格。

2026-12-29 抽 20 家和 FinMind 比對：四季獲利判斷與期初、期末權益全部一致，單季淨利只有 2915 一季差 1 千元（四捨五入）。

## 查核指令

中台要先啟動（`uv run uvicorn backend.data_service.main:app --port 8001`）。

```bash
uv run python -m backend.api.screen_fundamental 6488                 # 四項條件的計算結果
uv run python -m backend.api.check_fundamentals 6488 income_statement  # 資料品質
uv run python -m backend.api.audit_financials 2409 3481 --year 2025  # 和官方年報比對長債與股本
```

`check_fundamentals` 的 `status`：

| status | 意義 |
|---|---|
| pending_update | 來源落後已公布的期間 |
| needs_review | 和官方或人工核對的數字不符、缺值，或有多筆候選 |
| missing_data | 沒有資料，不等於股票不合格 |
| invalid_data | 結構、日期或數值不合法 |
| source_error | 連線、額度或其他來源錯誤 |
| service_outdated | 中台版本太舊，重新啟動即可 |
| unverified | 沒有發現問題，但仍未全面驗證 |

前六種 `can_screen` 為 false，最後一種為 null，永遠不會是 true。`freshness` 只表示不落後已知公告，不保證是目前最新。

`audit_financials` 加 `--all` 會查全市場，每家間隔 6 秒，遇到限流就停止並列出 `remaining`。結果寫到 `data/processed/`，旁邊的 `.exceptions.json` 依錯誤種類彙整。官方年報原件存在 `cache.db`，24 小時內不重抓。

普通股發行依年報股本變動明細逐列判斷：增資、可轉債轉換、員工配股為正就算發行；只有股票股利、減資、註銷庫藏股，且加總等於期末減期初時，才算沒有發行；出現「其他」或未知項目時維持未知。
