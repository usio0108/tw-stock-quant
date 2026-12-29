> 本檔只列尚未完成的項目：做完就刪掉對應內容，結論移到 ARCHITECTURE.md／NOTES.md，歷史在 git。編號不重排。
>
> 資料來源只採用免費可用的功能。單股優先用現成套件，大量同步優先用官方批次資料。免費額度不足時分批更新，未驗證免費權限的來源暫不採用。

| Data | Example | Where | Notes |
|---|---|---|---|
| 分析師目標價與人數（S05 剩餘部分） | 2026-12-28：2330 目標價 3,422.71 元、35 位 | 現行 Yahoo `.info`；沒有找到免費官方替代來源 | 預測期間、樣本及更新日無法得知，只供參考，不可用於選股。 |
| 半年報公司與歷史期間核對（S10、S11 剩餘部分） | 7812 的 FinMind 資料有 2026 Q3、缺 Q1，結果為 `not_compared`。 | 交易所整批資料只有最新一期 | 半年申報公司缺單季，不能相加核對。過去各期要靠 S15 的 MOPS 單家查詢。 |
| 季中現金流量與自由現金流（S12 剩餘部分） | 1101 前三季 2026／2025：17,234,670,000／18,912,998,000 元 | 同一 MOPS 入口把 SSEASON 改為 1～3 | 目前只核對年報的全年營業現金流，季中累計不核對，現有計算也沒用到。資本支出與自由現金流尚未計算。非曆年制公司不支援。沒有子公司、只編個別報表的公司（例如 2816）查不到合併年報，不能核對。 |
| 較早月份的營收核對（S13 剩餘部分） | 近三個月年增率用到 6 個月份，官方整批只含當月、上月、去年同月。 | `monthly_revenue` 表（已可回補歷史月份） | 其餘三個月份沒有自動核對。實際公告日見 S17。 |
| 年報長債的缺口（S15 剩餘部分） | 2025 年報抽 18 家，16 家可自動取得兩個年度的長債。6488 的租賃併在「其他非流動負債」（附註為 649,360 千元），1409 用另一個租賃標籤。 | [官方年報解析](../backend/data_service/sources/official.py) | 租賃沒有單獨列示時維持未知，要讀附註才能補。異業、金融業與只編個別報表的公司不支援。 |
| 開始記錄前的月營收公布日（S17 剩餘部分） | 2026-12-01 至 12-14 標題含營收字樣的重大訊息只有 40 家，其他公司沒有另發公告。 | 有發重大訊息的公司可用 `announcements_sync --from` 回補。其餘未找到免費來源。 | 沒有證據的月份公布日留空。出表日、[FinMind 入庫日](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/) 及 [FinLab 預設月營收索引](https://studio.finlab.finance/docs/reference/data) 均不代表實際公告日。 |
| 已下市櫃公司的歷史公告（S19 剩餘部分） | MOPS 2016 年 3 月營收彙總頁共 1,613 家，沒有任何一家是之後才下市櫃的。 | 尚未找到免費來源。可用 `daily_prices_raw` 的歷史日行情回推當時有哪些公司。 | 目前的完整性檢查以現有清單為準，缺了已下市櫃公司也看不出來。直接回測會有存活者偏差。[公司新聞追蹤](../backend/data_service/sources/announcements.py#L249)及[來源驗證](../backend/screening/fundamental_quality.py#L62)仍限台積電、友達、環球晶、群創。 |
| 前三季單季科目核對（S20 剩餘部分） | 台積電 2026 Q2 單季營收、環球晶同期單季 EPS 人工查過相符。 | MOPS `t164sb01` 把 SSEASON 改為 1～3，一家一季查一次 | 目前自動核對的是最新一期累計與最近年報的兩個年度，前一年第一到第三季沒有單獨核對，四季相加錯位時看不出來。兩年內重編過的公司（例如 2734、1409）會標為需核對，相關條件暫不判定。 |
| F-score 普通股發行的缺口（S21 剩餘部分） | 21 家 2025 年報中，2454 的普通股增加只列在「其他」，無法判斷。 | 年報附註 | 原因列為「其他」時維持未知，要讀附註才能補。只編個別報表的公司不支援。可轉債轉換與員工配股不論金額都算有發行。 |

## 資料處理與運算查核

| 項目 | 實測範例 | 現行程式 | 結果與限制 |
|---|---|---|---|
| 還原日 K 缺日核對（C01 剩餘部分） | 首次載入若來源中間漏一天，目前看不出來。 | [adjusted.py](../backend/data_service/sources/adjusted.py) 只在除權息重抓時核對已存日期是否齊全。 | 建議用 `daily_prices_raw` 有收盤價的日期核對 `daily_prices_adjusted`，缺漏時定向回補。需先完成 server 歷史回補。 |

## 技術選股與基本面查核

離線查核涵蓋技術選股、基本面篩選、官方報表解析與品質檢查，既有測試共 84 項通過。F09 另以模擬資料重現 R04。

| 技術規則 | 明確公式／門檻（technical.py 行號） | 分數與使用 |
|---|---|---|
| 趨勢 | `Ct>SMA20t>SMA60t`（94） | 通過30分，必須通過 |
| MACD | `DIFt>0` **或** `DIF前<=signal前 且 DIFt>signalt`（67、101） | 通過25分，必須通過 |
| 動能 | `40<=RSI<=70` **或** `K前<=D前 且 Kt>Dt 且 Kt<80` | 通過25分，必須通過。任一組有效且成立就通過；都不成立時兩組須皆有效才判未通過，否則為資料不足 |
| 量能 | `Vt/前5根均量>1.5`（124） | 通過15分，必須通過 |
| 當根型態 | 當根存在任一 bullish 型態（74、131） | 加5分，可不通過；不補足前四規則 |
| 合計 | score=五項得分相加；passed=前四項全真（138） | 僅 CLI／Python；**沒有接到 `/api/screening` 示範總分**，非勝率 |

| ID／項目 | 來源欄位／位置 | 轉換及公式 | 使用位置 | 待核實事項 |
|---|---|---|---|---|
| F01 四季 EPS | S10.EPS；[screening/fundamental.py:115](../backend/screening/fundamental.py#L115) | 最新損益表期末往回4個連續季度；逐季 EPS>0，**不加總 EPS、不推導 Q4** | 基本面 EPS 卡片、研究條件 | 跨季基本／稀釋 EPS 與股數基準；與 S05 近12個月 EPS 不同 |
| F02 TTM ROE | S10.IncomeAfterTaxes、S11.Equity；[screening/fundamental.py:120](../backend/screening/fundamental.py#L120) | 四個單季合併淨利加總 / ((最早季前一期 Equity+末期 Equity)/2) ×100；門檻>12% | ROE卡片、研究條件 | 合併淨利／合併權益，不是歸母口徑；各期來源完整度；期初期末權益均須正 |
| F03 月營收 YoY | S13；[screening/fundamental.py:131](../backend/screening/fundamental.py#L131)、`:196` | (當月revenue/去年同月revenue−1)×100；最新3個連續所屬月都>0%；另輸出最新6個日曆月含缺值 | 成長研究條件、六個月表；顯示億元=元/1e8 | 去年同期必須>0、當期不得負；不是3月加總YoY，非來源內建成長率 |
| F04 年度 F-score 輸入 | S10/S11/S12/S21；[screening/fundamental.py:143](../backend/screening/fundamental.py#L143) | 以最新損益期末決定最近完整年度，非12月則往前1年；本年與前年度損益各加4個單季，CFO取各年度12/31；資產需再前一期；長債=非流動公司債+借款+租賃 | 九項表、總分；完整分數>=6為研究門檻 | 產業含金融／保險／證券／金控時拒用F-score；補充只限指定股票年度，不從股本變化猜是否發行 |
| F05 官方金額／股權證據 | S15；[official.py:91](../backend/data_service/sources/official.py#L91)、`:108`、`:158` | 無維度期末 TWD 負債，value=Decimal(移除逗號文字)×10^scale，需整數；tag 為 LongtermBorrowings／NoncurrentPortionOfNoncurrentBondsIssued／NoncurrentFinanceLeaseLiabilities；普通股維度另允許負號 | 官方查核 raw records；保留本年／前年12/31負債、兩年普通股明細 | 驗證公司、年度、Consolidated report；僅支援兩種數字format；部分／歧義保持null，不等同全份財報正確；公司債、借款缺列且各大項加總等於合計時記為 0（`derived_zero`） |
| F06 官方普通股變動 | [official.py](../backend/data_service/sources/official.py) `_ordinary_equity` | 依變動原因判斷：增資、轉換、員工配股為正→true；明細加總等於期末減期初，且只有股票股利、減資、註銷庫藏股或沒有變動→false；其他→null | F-score 的 no_equity_issued，人工核對優先 | 需完整普通股維度；「其他」列要看公司附註 |
| F07 FinMind／官方比對 | [audit_financials.py:18](../backend/api/audit_financials.py#L18) | LongtermBorrowings↔noncurrent_borrowings、BondsPayable↔noncurrent_bonds；同股票／期末恰一筆且 `==` 才 matched；未比租賃 | 逐公司 JSONL、`.exceptions.json`；預設間隔6秒，429/503／路由過時停止並列remaining | 精確等值不接受精度差；只兩個科目，不是完整長債／整份財報認證；輸出用w會覆蓋同名檔，執行前須選好路徑 |
| F08 人工精度比對 | S20；[fundamental_quality.py:146](../backend/screening/fundamental_quality.py#L146) | round_half_up(來源值/precision) 與 reference_value/precision 等值；缺／重複／不符→問題 | quality.checks→依賴科目阻擋 | reference_value 須對齊precision；沒有自動審核新增人工參考的basis/unit，不能只核數字 |
| F09 新鮮度與阻擋 | [fundamental_quality.py:113](../backend/screening/fundamental_quality.py#L113)、[screening/fundamental.py:86](../backend/screening/fundamental.py#L86) | 只用 published_on<=查詢end的人工／自動公告；latest_period<公告period→pending_update；rule依 table/period/field 掛品質問題、清 condition_met | 品質CLI、基本面warning／verdict | at_least_announced/reviewed_period不是全市場最新保證；公告查詢失敗且交易所也未確認最新一期時，依賴最新期間的條件設為未知；歷史修訂與公告可得時間未完整保存 |

| 訊號 ID | 實際公式／成立條件 | 欄位來源／待核實 |
|---|---|---|
| positive_roa | NIy/A0y>0 | S10＋S11；期初資產正 |
| positive_cfo | CFOy/A0y>0 | S12全年＋S11 |
| improving_roa | NIy/A0y>NIp/A0p | 兩年各自期初資產，不是平均資產ROA |
| cash_exceeds_profit | CFOy>NIy | 同年同合併口徑；不是中期累計比單季 |
| lower_leverage | Dy/((A0y+A1y)/2)<Dp/((A0p+A1p)/2) | S21長債＋S11平均資產 |
| improving_liquidity | CAy/CLy>CAp/CLp | CurrentAssets/CurrentLiabilities；CL正 |
| no_equity_issued | 本年 equity_issued 明確為 false | S21 人工核對或年報明細；unknown不是false |
| improving_margin | GPy/Ry>GPp/Rp | S10；營收分母正 |
| improving_turnover | Ry/A0y>Rp/A0p | S10＋S11；使用期初資產 |

## 市場與個股 API 查核

| 入口 | 實測範例 | 現行程式 | 待決事項 |
|---|---|---|---|
| `/api/market` | 離線連續呼叫 GET 兩次，均回傳 2026-06-30 13:30（台北時間）及「多頭／積極」，與示範物件一致。 | [路由](../frontend/src/app/api/market/route.ts) 直接回傳[固定資料](../frontend/src/lib/mock-data.ts#L14)，包含景氣燈號、美元兌台幣、美債 10 年期殖利率、三大法人、漲跌家數、成交量值及市場環境。[市場頁](../frontend/src/components/market-overview-view.tsx#L272) 已標示示範，指數另走 /api/market/indices。 | [架構文件](../ARCHITECTURE.md#L114) 未定義「美債穩定」「外資大賣」的期間、門檻及訊號衝突規則。已決定先呈現各項可核實數據與各自更新時間，環境和操作強度顯示「尚未判定」，判斷規則留待策略階段，尚未實作。 |
| 景氣、匯率與美債 | 2026-12-28 查得景氣檔末列為 2026 年 10 月 40 分紅燈。美元兌台幣 12-28 為 33.042，12-24 為 33.053699。美國十年債殖利率 12-23、12-24 均為 5.028%。 | [國發會 #6099](https://data.gov.tw/dataset/6099) ZIP 內按景氣對策信號欄找 CSV。已裝 yfinance 查 USDTWD=X、^TNX 的 Close。 | 各卡顯示自己的資料年月或日期。差值用同序列前一筆，殖利率變化以百分點表示。當日報價可能尚未收盤。 |
| 上市三大法人 | 2026-12-24 外資及陸資（不含外資自營商）+253.00、投信 −49.90、自營商 +20.69 億元，合計 +223.79 億元。 | [TWSE BFI82U](https://www.twse.com.tw/rwd/zh/fund/BFI82U?dayDate=20261224&type=day&response=json) 指定交易日取買賣差額。 | 自營商合併自行買賣與避險，原始元數相加再換億元，核對官方合計。 |
| 上市市場廣度及量值 | 2026-12-24 股票上漲 651（漲停 18）、下跌 321（跌停 1）、持平 105。大盤成交 5,882.95 億元、79.92 億股。 | [TWSE MI_INDEX](https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20261224&type=MS&response=json) 取股票欄及成交統計總計，金額與股數均與 [FMTQIK](https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK) 相符。 | 漲跌停已含在漲跌家數內，未成交、無比價另列。廣度只計股票，成交總計含其他證券。 |
| `/api/market/futures` | 2026-12-24 台指期 202701 一般時段最後成交 38,306 點、漲 942 點，減同日加權收盤 38,040.02 得 +265.98 點。外資及陸資多方 6,071 減空方 105,555 為 −99,484 口。 | [期交所日行情](https://openapi.taifex.com.tw/v1/DailyMarketReportFut) 篩 TX、一般、近月單式契約的 Last 和 Change；[法人統計](https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate) 取臺股期貨外資及陸資 OpenInterest(Net)。 | [期貨卡](../frontend/src/components/market/futures-card.tsx) 仍用常數。免費盤後資料可用，非即時。價差為各自收盤價之差，排除夜盤、跨月價差及結算價，日期不同留空。法人數據未拆月份。 |
| `/api/market/rankings` | 2026-12-28 同次查詢，[上市](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL) 1,406 筆中台積電交易日為 12-24，[上櫃](https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes) 13,797 筆中環球晶為 12-28。上市半導體類指數 12-24 漲 2.17%。 | 現行排行為常數。按 `securities` 篩股票，成交值用 TradeValue／TransactionAmount，比較原始元數。漲跌幅須確認當日有效基準，不能用次日參考價。 | 只合併同日資料。已決定並列 [TWSE 官方指數](https://openapi.twse.com.tw/v1/exchangeReport/MI_INDEX) 與上市櫃同產業個股等權平均（有效個股報酬率總和除以有效檔數）。標示市場範圍與樣本數，缺官方對應指數時留空。尚未實作。示範的「傳產」缺少成分定義。 |
| `/api/market/news` | 2026-12-28 用 feedparser 讀取[中央社財經 RSS](https://feeds.feedburner.com/rsscna/finance) 取得 20 則，首筆 15:10:43 +08:00。 | 現行僅示範標題。建議保留發布時間、標題、出處及原文連結，與官方重大訊息（`announcements` 表）分流。 | 限符合[中央社訂閱規範](https://www.cna.com.tw/about/rss.aspx)的個人或非營利組織非商業使用，標明中央通訊社。財經快訊不保證涵蓋全市場。 |
| `/api/stock/[ticker]/news` | FinMind SDK taiwan_stock_news 查 2026-12-24，2330 回 32 筆、6488 回 2 筆。 | 現行只將公司名稱插入示範新聞。免費單股查詢指定 stock_id、start_date，回傳 date、stock_id、link、source、title。 | 實測指定跨日 end_date 遭拒，省略代碼整批查詢也遭拒。按需逐日查詢並快取，日期字串未附時區，須核實後再轉 ISO 時間。 |
| `/api/stock/[ticker]/chip` 法人及融資券 | 2026-12-24 台積電外資及陸資（不含外資自營商）+3,014,681 股、投信 +134,312 股、自營商 +652,926 股。台積電融資 27,570 張（−418）、融券 19 張（+3）；環球晶融資 7,925 張（−100）、融券 0 張（不變）。 | 現行忽略代碼。單股用 FinMind SDK taiwan_stock_institutional_investors、taiwan_stock_margin_purchase_short_sale。批次取 [TWSE 法人](https://www.twse.com.tw/rwd/zh/fund/T86?date=20261224&selectType=ALL&response=json)、[融資券](https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date=20261224&selectType=ALL&response=json)、[TPEx 法人](https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading)、[融資券](https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance)。 | 台積電三類法人及兩檔融資券均與 SDK 一致。法人原始股數換張，普通股每千股一張，自營合併自行及避險。上櫃法人回傳 12-28、融資券 12-24，分開標日，不能跨日比對。 |
| 千張大戶持股比例 | 2026-12-24 台積電 84.09%、環球晶 64.11%。 | [集保股權分散表](https://opendata.tdcc.com.tw/getOD.ashx?id=1-5) 一次回傳 70,788 筆資料。清除代號尾端空白，取持股分級 15 的占集保庫存數比例。 | FinMind 免費帳號查持股分級遭拒。比例分母為集保庫存，非總發行股數，依集保資料日期顯示。 |
| `/api/screening` | [示範資料](../frontend/src/lib/mock-data.ts#L102) 固定台積電 92 分，進場 2,480～2,520、停損 2,350。 | [路由](../frontend/src/app/api/screening/route.ts) 直接回傳常數。現行技術評分為 5 分的倍數，基本面另有研究條件。 | [架構規劃](../ARCHITECTURE.md#L147) 列有停損候選規則，尚未定義綜合分數、進場區間及配置。已決定（尚未實作）先分列技術、基本面和籌碼，未定欄位留空，待策略驗證再整合。 |

## 已複查問題

| ID／優先 | 證據位置、觸發條件 | 影響與最小處理方向 | 確定程度 |
|---|---|---|---|
| R10／P2 長歷史分頁載入（剩餘部分） | 指標已改用完整歷史計算、只傳顯示區間，傳輸上限也提高到 16 MiB。 | 日線選單最長 1 年，全部只供月線，目前不會超限。 | 向左捲動時自動載入更早資料尚未實作，現在要改選較長區間。 |

## 審查範圍與研究依賴

| 範圍 | 審查內容及界線 |
|---|---|
| `backend/data/`、`data_service/` | 股票清單、六個來源模組、TTL、SQLite 與人工參考 JSON；外部來源見上方資料盤點 |
| `backend/indicators/`、`screening/`、`api/` | 所有現有指標、品質判斷、技術／基本面條件及官方批次查核；未實作的回測／投組不當成現有功能 |
| `frontend/src/` | 全部 API 路由來源、資料合約、圖表／速查／自選股與示範資料；UI 包裝元件另查使用關係 |
| 根目錄、`scripts/`、`.github/`、`docs/` | 依賴、Docker／部署、檢查腳本、既有公式與計畫文件交叉核對；測試唯讀作為預期行為證據 |
| `.agents/skills/` | 視為工具本體，未審查其第三方實作、未刪除；不把技能示例當專案產物 |


| 資料／入口 | 欄位與運算 | 使用位置／程式證據 | 待核實／尚未存在 |
|---|---|---|---|
| 計畫與研究依賴 | FRED DGS10／fredapi、pytrends、Telegram、APScheduler、Alphalens、回測／最佳化套件 | [架構規劃](../ARCHITECTURE.md#L285)、[研究依賴](../pyproject.toml#L18) | 安裝或寫入藍圖不等於已串接；本次來源程式搜尋未見實作，不列為現有抓取來源 |

## 程式精簡候選（未刪除）

| 排序／標籤 | 可刪／縮小的具體位置 | 證據、替代與影響 | 確定程度 |
|---|---|---|---|
| 1 `delete` | [ui/chart.tsx:273](../frontend/src/components/ui/chart.tsx#L273) 的ChartLegend／ChartLegendContent及exports | 全frontend/src只有定義／exports；screening-view只用ChartContainer/Tooltip/TooltipContent。可刪約56行的unused圖例段及exports；保留tooltip共用getPayloadConfigFromPayload | 靜態無呼叫；不刪整個chart或recharts，圓餅仍用 |
| 2 `delete` | [ui/progress.tsx:54](../frontend/src/components/ui/progress.tsx#L54) ProgressLabel/ProgressValue | 全src無外部引用；screening只用Progress，刪兩個未用wrapper約22行及exports即可；Track/Indicator仍被內部使用 | 靜態無呼叫 |
| 3 `delete` | [ui/toggle.tsx:30](../frontend/src/components/ui/toggle.tsx#L30) 的Toggle wrapper | ToggleGroup直接用Base UI Toggle，只引用此檔toggleVariants；可刪wrapper約14行及對應unused import/export，**保留variants** | 靜態無呼叫；不可整檔刪除 |
| 4 `delete` | [main.py:1](../main.py#L1) 的Hello from stock-analysis入口（6行） | Docker／dev／文件啟動均使用backend.data_service.main或Next；沒有專案功能呼叫。替代：無 | 靜態未見使用；手動跑根main的外部習慣未知 |
| 5 `shrink` | stock-analysis-view.tsx:57、watchlist-view.tsx:16的同形fmtChange | 完全相同的漲跌字串格式；若已因格式變更同時維護兩份，可放既有utils.ts。當下不需另建formatter服務 | 已確認重複；小函式共用收益低，非必改 |
| 6 `yagni` | pyproject.toml:18 research與:42 default-groups | research套件在目前backend／frontend來源沒有執行呼叫，多數是未來藍圖；先前 uv run因research→backtesting→bokeh下載而先失敗。日常啟動可考慮明確選group，**不因未接功能就刪研究工具** | 靜態使用關係＋先前下載失敗；不知使用者repo外研究方式，未建議刪依賴 |
## 先前清理與驗證紀錄

以下為早期審查紀錄。2026-12-28 使用專案既有虛擬環境執行 `.venv/Scripts/python.exe -m pytest -q`，165 項通過、4 項警告。已決定的改動仍待實作。

| 8 `shrink` | docs/ARCHITECTURE.md:3、:29及末段的Archify圖連結／產物說明 | 本次刪圖後會失效；文件還有現行架構說明，**保留整份**，於本報告列出殘留引用。依本次只新增盤點文件的範圍，未順手改舊文件 | 已確認；不是可確定由Archify生成的文件 |

| 刪除檔案（相對共同父目錄） | 明確歸屬證據 | 刪除前bytes |
|---|---|---:|
| candidate.json | schema_version=1、diagram_type=architecture；meta.title台股分析系統、repository.url=neilyonglu/tw-stock-quant，output指同目錄HTML，sources指向本專案程式 | 5700 |
| tw-stock-quant.html | delivery/finalize/browser-check三份收據的同一路徑、SHA及大小均指向此互動架構圖；實際檔案SHA與收據一致 | 822308 |
| tw-stock-quant.delivery.json | command=deliver/type=architecture，receiptId=`6a877081-c7e3-4d81-af3e-26277b870b2b`，明列candidate及HTML | 646 |
| tw-stock-quant.finalize.json | command=finalize，stages.command明列`.agents/skills/archify/bin/archify.mjs deliver architecture`與上述input/output及repo-root | 36193 |
| tw-stock-quant.finalize-summary.json | command=finalize，specification/artifact SHA，evidence明列finalize與browser-check收據 | 1627 |
| tw-stock-quant.browser-check.json | command=browser-check、evidenceKind=automated-browser、deliveryReceiptId與delivery一致，artifact SHA指同HTML | 22098 |

| 命令／方法 | 本次實際結果 | 可以證明／不能證明 |
|---|---|---|
| `uv run pytest` | **未進入測試**，exit1；uv預設cache下sdists-v9/.git存取被拒(os error5) | 不是測試失敗，也不是測試通過 |
| PowerShell設`$env:UV_CACHE_DIR=Join-Path (Get-Location) '.uv-cache'`後`uv run pytest` | **仍未進入測試**，exit1；建立.venv後，research/backtesting的bokeh==3.9.1輪子下載遭網路限制(os error10013) | 不改pyproject／測試、不降低原驗證標準；需可存取既有cache或依賴下載後重跑指定命令 |
| Node stdin離線時間斷言 | exit0：Date.UTC建立09:00，轉Asia/Taipei得17:00 | 舊版 R01 紀錄，現行格式化已修正；沒有執行完整UI |
| `uv run --no-sync python -`離線分時假來源 | exit0：stdlib MagicMock替代yfinance history，執行真fetch_intraday，daily=[99,100]、當日分鐘101，斷言prev_close==99 | 舊版 R02 紀錄，現行取值已修正；不聲稱實際Yahoo今日發生同狀態 |
| `uv run --no-sync python -`離線品質評估 | exit0：唯讀AST擷取現有test_fundamental_screening.sample；只繞過未安裝的指標套件初始化，執行真品質／基本面模組；加入公告source_error後EPS仍True，passed仍None | 證明R04；未安裝pandas/TA-Lib，沒有執行完整指標套件或pytest |
| 檔案／來源掃描、SHA核對、最終git差異 | 六個產物的身份先驗證才刪除；最終確認只有本文件及六項刪除屬worker差異 | 沒有stage、commit、push、改branch或git metadata；原有技能stage保留；獨立verifier仍須驗收 |
