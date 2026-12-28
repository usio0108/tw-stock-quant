> 本檔只列尚未完成的項目：做完就刪掉對應內容，結論移到 ARCHITECTURE.md／NOTES.md，歷史在 git。編號不重排。
>
> 資料來源只採用免費可用的功能。單股優先用現成套件，大量同步優先用官方批次資料。免費額度不足時分批更新，未驗證免費權限的來源暫不採用。

| Data | Example | Where | Notes |
|---|---|---|---|
| 分析師目標價與人數（S05 剩餘部分） | 2026-12-28：2330 目標價 3,422.71 元、35 位 | 現行 Yahoo `.info`；沒有找到免費官方替代來源 | 預測期間、樣本及更新日無法得知，只供參考，不可用於選股。 |
| 國際指數點位及漲跌幅（S09） | 2026-11-12 上證收盤 3,655.83 點，Yahoo 與上海證交所一致 | 暫定沿用 Yahoo／yfinance：道瓊 `^DJI`、那斯達克綜合 `^IXIC`、日經 225 `^N225`、上證 `000001.SS` | 現行取最近兩根日 K 收盤計算 `(最新−前收)÷前收×100`，取到 2 位，缺少兩根時省略；30 秒程序內快取不代表來源每 30 秒更新或即時，分母零及單一請求例外中止整組待修正。2026-11-13 四個 Yahoo 代碼均取得資料；上證僅以 2026-11-12 一日官方收盤抽樣一致，道瓊、那斯達克、日經尚未獨立比較。各市場時區和交易日不同，須逐項顯示來源日期、時間、盤中／收盤及延遲狀態，缺失不猜測，server 共用快取並顯示失敗或過舊。yfinance 文件稱 Yahoo Finance API 資料供個人使用，對外網站展示授權及穩定性未確認；S&P DJI、Nasdaq、Nikkei、上海證交所官方來源及授權條件待逐一核對。 |
| 綜合損益表（S10） | 2026 前三季：1101 營收 112,522,875,000 元、稅後淨利 7,921,300,000 元；6488 分別為 44,069,861,000 元、7,179,871,000 元 | 暫定繼續用 FinMind `TaiwanStockFinancialStatements` 取得歷史單季資料；TWSE `opendata/t187ap06_L_ci`、TPEx `mopsfin_t187ap06_O_ci` 等依市場及產業的官方整批資料核對最新累計 | 現行 [fundamental.py](../backend/data_service/sources/fundamental.py#L27) 每次按股票及日期區間查詢，使用 EPS、IncomeAfterTaxes、Revenue、GrossProfit；驗證日期與有限值、依日期排序，程序內快取 1800 秒，僅部分公司有公告追蹤。2026-11-13 抽查上市一般業 1101、上櫃一般業 6488：官方 2026 Q3 累計營收、稅後淨利以千元換元後，均與 FinMind Q1＋Q2＋Q3 相同；官方累計基本 EPS 分別 0.63、15.00 元，亦與兩檔 FinMind 三季 EPS 相加相同。**僅兩公司、一期、所列科目抽樣，不代表其他股票、期間或科目正確。** FinMind 說明金額為新台幣元、一般為單季，EPS 為每股元；半年報公司與金融業科目另有差異。配股或股票分割可能使各季 EPS 股數基準不同，不能保證跨季直接相加；基本／稀釋 EPS、合併／個別報表及財報修正口徑須核對。該次官方兩端回應分別 752、442 筆，均為 2026 Q3；兩端點規格無指定年份、季度參數，不代表官方沒有其他歷史資料。MOPS 可查歷史財報，其程式取得方式、批次量與穩定性待查；2330 當次 FinMind 僅至 Q2，官方該批亦未找到，不可推論尚未公告或永久缺資料。須保存財報期間、取得時間及公告日證據，季末不是公告日；資料不足或來源差異保留未知，server 共用快取並處理 FinMind 額度、更新落後及修訂。TWSE 每 5 秒最多 3 次為專案要求。 |
| 資產負債表（S11） | 2026-09-30 期末，依序為總資產、權益總計、流動資產、流動負債（新台幣元）。1101 台泥：602,031,626,000、304,206,691,000、203,249,422,000、107,497,296,000。6488 環球晶：301,635,986,000、145,868,241,000、162,070,902,000、99,157,572,000。 | 單股歷史優先用 [FinMind SDK](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/) `DataLoader.taiwan_stock_balance_sheet`（`TaiwanStockBalanceSheet`）。最新一期大量同步優先用上市 [TWSE](https://openapi.twse.com.tw/v1/opendata/t187ap07_L_ci) 與上櫃 [TPEx](https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap07_O_ci) 分業整批資料。兩個連結只涵蓋一般業，本次各回傳 1,057、896 筆，其他產業須另查對應端點及欄位。 | 2026-12-28 抽查兩家公司 2026 Q3，官方千元乘 1,000 後，與 FinMind SDK 2.0.4 的 TotalAssets、Equity、CurrentAssets、CurrentLiabilities 共 8 筆全部相符。[現行程式](../backend/data_service/sources/fundamental.py#L27)（`dataset=balance_sheet`）直接呼叫 REST。SDK 僅列於 research 依賴，免費帳號實測無法一次取得指定日期全市場資料。官方公司代碼欄分別為「公司代號」與 SecuritiesCompanyCode。期末餘額不可跨季加總，出表日與季末日均不能代替公告日。[TTM ROE](../backend/screening/fundamental.py#L125) 用期初、期末權益總計的平均值搭配合併淨利。台泥權益總計含非控制權益 63,889,055,000 元，若誤取歸母權益會只剩 240,317,636,000 元。年度 F-score 用總資產與流動項目。兩份官方摘要均無長期借款、應付公司債、非流動租賃負債明細，[長債查核](../backend/api/audit_financials.py#L18)另依 S21 比對 LongtermBorrowings、BondsPayable，租賃未納入 FinMind 比對，缺值不可補零。其他期別與產業未驗證。 |
| 現金流量表（S12） | 營業活動淨現金流量（新台幣元），依序為 1101 台泥、6488 環球晶。2025 全年：33,191,582,000、12,744,715,000。2026 前三季：17,234,670,000、6,379,662,000。 | 單股歷史優先用 [FinMind SDK](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/) `DataLoader.taiwan_stock_cash_flows_statement` 取得 `TaiwanStockCashFlowsStatement`的 `CashFlowsFromOperatingActivities`，以 MOPS 合併財報 iXBRL 核對（[台泥](https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=1101&SYEAR=2026&SSEASON=3&REPORT_ID=C)、[環球晶](https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=6488&SYEAR=2026&SSEASON=3&REPORT_ID=C)）。 | 2026-12-28 抽查兩家公司 2025 前三季、2025 全年、2026 前三季。官方 `ifrs-full:CashFlowsFromUsedInOperatingActivities` 期間均從 1 月 1 日起算，依 TWD、scale=3 乘 1,000 後，6 筆均與 FinMind SDK 2.0.4 相符。[現行程式](../backend/data_service/sources/fundamental.py#L27)（`dataset=cash_flow`）直接呼叫 REST。免費帳號實測無法整批查詢，[TWSE](https://openapi.twse.com.tw/swagger.json) 與 [TPEx](https://www.tpex.org.tw/openapi/swagger.json) 目錄未找到現金流量表端點。免費方案建議逐股限速、只補缺期並保存結果，定期複查修訂。2025 前三季取自 2026 Q3 比較欄。[品質檢查](../backend/screening/fundamental_quality.py#L16) 標為年初至今累計，不能直接加總各季。[年度 F-score](../backend/screening/fundamental.py#L163) 只取 12/31 全年值。現行計算不支援非曆年制，尚未計算資本支出與自由現金流。此次僅手動核對營業現金流，未驗證其他科目或全市場。 |
| 月營收（S13） | 2026 年 11 月與去年同月（新台幣元）：1101 台泥 13,955,298,000／13,121,753,000，年增 6.35%。6488 環球晶 5,035,382,000／4,711,626,000，年增 6.87%。 | 單股歷史優先用 [FinMind SDK](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/) `DataLoader.taiwan_stock_month_revenue`（`TaiwanStockMonthRevenue`）。最新月份整批同步優先用上市 [TWSE](https://openapi.twse.com.tw/v1/opendata/t187ap05_L) 與上櫃 [TPEx](https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O)，按公司代號、資料年月入庫。 | 2026-12-28 實測官方兩端各回傳 1,090、900 筆。兩檔當月與去年同月營收由千元乘 1,000 後，4 筆均與 FinMind SDK 2.0.4 相符。免費帳號查整批遭拒。[現行 REST](../backend/data_service/sources/fundamental.py#L27)（`dataset=monthly_revenue`）按 date 篩選。兩檔 11 月資料的 date 均為 12 月 1 日，查詢區間須涵蓋次月，歸期用 revenue_year、revenue_month。create_time 為 FinMind 入庫日（2026-04-21 起記錄），與官方出表日都不能代替公司公告日。[F03](../backend/screening/fundamental.py#L132) 要求近三個月各自年增率皆正，去年同月缺值或為零不可算。單次官方快照不足以驗證三個月，需保留歷史或回補。前端近六個月營收除以 1 億顯示。 |
| 股利分派（S14） | 114 年度台泥 1101 現金 0.8 元／股（資本公積），114 下半年環球晶 6488 現金 5.7 元／股（盈餘），114 年度臺企銀 2834 現金 0.3、股票股利 0.7 元／股。臺企銀 2026-08-04 除權息，FinMind date 為 08-10，現金發放日為 09-02。 | 單股歷史優先用 FinMind SDK 2.0.4 `DataLoader.taiwan_stock_dividend`（`TaiwanStockDividend`）。整批分派方案用上市 [TWSE](https://openapi.twse.com.tw/v1/opendata/t187ap45_L) 與上櫃 [MOPS CSV](https://mopsfin.twse.com.tw/opendata/t187ap45_O.csv)。2026-12-28 各取回 1,286、1,011 筆，出表日均為 12-27。[TPEx 舊端點](https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap39_O) 2,483 筆出表日全為 2021-08-04，不採作最新來源。 | 三檔所列金額與官方相符。現金看 CashEarningsDistribution、CashStatutorySurplus，配股看 StockEarningsDistribution、StockStatutorySurplus（元／股，不能直接當股數）。除息、除權、現金發放日分別取 CashExDividendTradingDate、StockExDividendTradingDate、CashDividendPaymentDate，另保留 AnnouncementDate、AnnouncementTime。依公司、所屬期間、期別與決議進度核對，方案不代表已入帳。環球晶 115 上半年董事會決議 6 元，當次 SDK 查至 2026-12-28 尚未見該筆。免費帳號整批查詢遭拒。[現行 REST](../backend/data_service/sources/fundamental.py#L27)（`dataset=dividends`）僅驗證代碼、日期與 JSON 格式，供原始資料查詢及品質摘要，未供 profile 殖利率卡片。 |
| 年度合併財報查核（S15） | 2025 年底長期借款／應付公司債／非流動租賃負債（新台幣元）：1101 台泥 67,266,620,000／98,372,810,000／6,032,481,000。6488 環球晶 7,564,868,000／35,679,196,000／649,360,000，最後一項取自[公司財報第 44 頁](https://www.sas-globalwafers.com/wp-content/uploads/2025/11/FY2025_GlobalWafers-Financial-Statement_consolidated-CH.pdf#page=44)。 | 借款、公司債優先沿用 S11 FinMind SDK。需核對原始金額、租賃或普通股發行時，按公司及年度取 MOPS 第四季合併 iXBRL（[台泥](https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=1101&SYEAR=2025&SSEASON=4&REPORT_ID=C)、[環球晶](https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=6488&SYEAR=2025&SSEASON=4&REPORT_ID=C)）。[批次查核](../backend/api/audit_financials.py#L36)逐股抓取，一份可查本年及上年比較欄。 | 2026-12-28 抽查兩檔 2025 年報及 2024 比較欄，借款與公司債 8 筆均與 FinMind 一致。兩檔 SDK 均未見獨立租賃科目。yfinance 的 Long Term Capital Lease Obligation 與台泥兩年原件相符，環球晶則與現行 iXBRL 解析結果一樣缺值，財報附註列 2025、2024 年各 649,360、749,455 千元。缺值不可補零。環球晶 2024 有普通股發行線索，2025 未見該列仍屬未知。[官方查詢](../backend/data_service/sources/official.py#L217) 限 10 MB，SQLite 按公司、年度、SHA 保存原件，有效快取 24 小時，每次重新解析。同 SHA 重抓更新取得時間。僅支援指定合併報表標籤與 TWD（見 F05），不自動回填 S21 或 F-score。 |
| 全市場重大訊息（S16，規劃） | 公司代號、發言日期與時間、主旨、說明 | 每日批次取得 [TWSE](https://openapi.twse.com.tw/v1/opendata/t187ap04_L) 與 [TPEx](https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O) | 2026-12-28 實測上市 4 筆、上櫃 3 筆。上市公司代號欄為「公司代號」，上櫃為 SecuritiesCompanyCode，發言時間 70002 須補為 070002。統一代碼欄位與時間格式，保留原文。發言日、事實發生日與出表日分開存，不能據此推定每期均已申報。 |
| 月營收實際公告日（S17，部分可查） | 台積電 2330 的 2026 年 7 月營收報告於 2026-08-10 13:51:09 發言。環球晶 6488 同年 8 月重大訊息清單未見「營收」字樣。 | [MOPS 歷史重大訊息](https://mopsov.twse.com.tw/mops/web/t05st01)（POST `ajax_t05st01`，TYPEK=all、isnew=false、民國年月、起訖日，co_id 留空按日批查或指定公司查整月）。公司官網補證。 | 2026-12-28 實測不指定公司查 8 月 10 日也找到台積電同筆發言，另有其他公司的營收更正。須核對代碼、年月、原文與版本，發言時間僅證明該則公告，不能直接套用到 S13 的修訂數值。缺證據留空，另存首次觀測時間。出表日、[FinMind 入庫日](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/) 及 [FinLab 預設月營收索引](https://studio.finlab.finance/docs/reference/data) 均不代表實際公告日。 |
| 季報與年報實際公告日（S18，可查文件上傳時間） | 2026 Q2 合併財報 PDF：台積電 08-14 13:59:44、環球晶 08-07 15:22:28。台泥 2025 年度合併財報 2026-03-11 21:36:19 上傳。 | 證交所電子文件查詢 `t57sb01`（co_id、民國報告年度 year、mtype=A、seamon 留空，Big5），實測 [2330](https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&co_id=2330&year=115&seamon=&mtype=A)、[6488](https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&co_id=6488&year=115&seamon=&mtype=A)、[1101](https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&co_id=1101&year=114&seamon=&mtype=A)。 | 一次查一家公司全年。環球晶董事會通過訊息為 08-04 15:16:23，早於文件上傳。保留報表別、語言、期別、檔名（如 202602_6488_AI1.pdf）、上傳時間與版本。僅證明該文件上傳，不能代替首次公開日或直接回填 S10–S12、S15。 |
| 歷史公告回補與完整性驗證（S19，規劃） | 各市場、期間應有筆數、已核實筆數與缺漏清單 | market.db 的 `securities`、S16–S18 及四家官網樣本 | 實測 MOPS 歷史月營收 [上市](https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_115_11_0.html)、[上櫃](https://mopsov.twse.com.tw/nas/t21/otc/t21sc03_115_11_0.html) 可回補 2026 年 11 月數值，未見逐公司發布時間。先分上市、上櫃比對同一期間的股票清單與發布紀錄，另列重複及更正。歷史回補須含已下市櫃公司，按當期掛牌狀態及申報頻率核對。保留來源、取得時間與更正版本，尚未確認能免費完整回補全市場實際公告日。無證據時公告日留空；有保存當時版本者，可從首次觀測時間起使用。[現行抓取](../backend/data_service/sources/announcements.py#L249)及[來源驗證](../backend/screening/fundamental_quality.py#L62)仍限台積電、友達、環球晶、群創，未接全市場。 |
| 公告與財報科目核對（S20） | 2026-12-28 實測 FinMind SDK 與 MOPS 合併財報，台積電 2026 Q2 單季營收 1,270,380,250 千元換算為 1,270,380,250,000 元，環球晶同期單季基本 EPS 7.90 元，兩筆相符。[台積電 Q3 業績摘要](https://pr.tsmc.com/schinese/news/3346) 發布日為 2026-10-15。 | 全市場建議先依 S16–S18 核對公告期間，沿用 S10–S13 的免費批次資料比對同口徑科目。單季明細按需查 S15 同一 MOPS 入口（[台積電 Q2](https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=2330&SYEAR=2026&SSEASON=2&REPORT_ID=C)、[環球晶 Q2](https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=6488&SYEAR=2026&SSEASON=2&REPORT_ID=C)），人工保留差異證據。 | 環球晶 2025 全年基本 EPS 15.29 減前三季 10.68 得 4.61，與 FinMind 及[人工參考](../backend/data/fundamental_references.json)相符。[公司簡報第 6 頁](https://www.sas-globalwafers.com/wp-content/uploads/2026/03/GWC_company-profile_20260311-CH.pdf#page=6)列 Q4 為 4.60，並說明各季加權平均股數不同。4.61 僅能驗證差額算法，不宜當作公司公布的單季值。[現行品質檢查](../backend/screening/fundamental_quality.py#L113)按公告判斷資料落後，按指定精度 ROUND_HALF_UP 比較，異常可阻擋相關條件，不覆寫 FinMind。業績摘要與完整財報分開記錄，審查日期看各筆 reviewed_on。 |
| F-score 長債與普通股發行補充（S21） | 2026-12-28 抽查台積電、環球晶、友達、群創 2025 年合併財報及 2024 比較欄。S15 解析的 24 筆期末金額中，長期借款 8/8、公司債 4/8、非流動租賃負債 6/8 有值，18 筆均與人工紀錄相符。S11 FinMind SDK 取得相同的 8 筆借款及 4 筆公司債。 | 建議全市場沿用 S11，按公司及年度用 S15 核對及補租賃。缺項再查財報附註與母公司普通股權益變動，保留原件版本及頁碼。[現行 F04](../backend/screening/fundamental.py#L170) 只讀[人工補充檔](../backend/data/fundamental_supplements.json)，按代碼與年度唯一配對，三項相加供槓桿比率比較。 | [環球晶年報第 44 頁](https://www.sas-globalwafers.com/wp-content/uploads/2025/11/FY2025_GlobalWafers-Financial-Statement_consolidated-CH.pdf#page=44)列 2025、2024 年非流動租賃負債各 649,360、749,455 千元。友達、群創兩年公司債依既有人工查核為零，本次重抓兩份 PDF 的 SHA-256 均與紀錄一致。缺標籤不可補零。8 筆發行判斷中，解析器僅辨識環球晶 2024 年發行線索，其餘 7 筆未知。只有明確未發行才能取得該分，不能從股本淨變動推斷。 |

## 資料處理與運算查核

| 項目 | 實測範例 | 現行程式 | 結果與限制 |
|---|---|---|---|
| 還原日 K 缺日核對（C01 剩餘部分） | 首次載入若來源中間漏一天，目前看不出來。 | [adjusted.py](../backend/data_service/sources/adjusted.py) 只在除權息重抓時核對已存日期是否齊全。 | 建議用 `daily_prices_raw` 有收盤價的日期核對 `daily_prices_adjusted`，缺漏時定向回補。需先完成 server 歷史回補。 |
| 現價與漲跌幅（C04） | 離線模擬末價同為 105 元。前一根日、5 分、週、月 K 收盤分別為 100、106、95、110 元，API 回傳 +5.00%、−0.94%、+10.53%、−4.55%。 | [get_stock_data.py](../backend/api/get_stock_data.py#L91) 用最後一根收盤作現價，減同週期前一根收盤得漲跌額，再除以前一根收盤乘 100 得漲跌幅，輸出取小數兩位。 | 個股標題與速查隨圖表週期改變，自選股固定用日 K。只有一根時漲跌額與百分比均為 0；前值 0、末價 105 時顯示 +105 元、0%。兩者均無有效百分比基準，見 R03。 |
| SMA／EMA（C05） | 離線模擬同一檔日 K，短區間為 19 根 110 元加最後一根 111 元，長區間在前面加 100 根 100 元。兩者末根 SMA20 均為 110.05，EMA26 分別為 110.0741、107.9286。 | [trend.py](../backend/indicators/trend.py#L6) 的 SMA20／60 取最近 20／60 根收盤均價，未滿窗留空。EMA 以首根收盤為初值，每根以 2/(n+1) 加權新值。[個股 API](../backend/api/get_stock_data.py#L89) 只用所選期間計算，SMA 供圖表及速查，EMA 供 MACD。 | 已重現只改顯示期間就改變末根 MACD 線位置。短區間柱值 +0.0638，長區間 −0.2550。已決定採 B 方案（尚未實作）：同股、同週期以本地完整可用歷史計算，每根只用當時及之前的資料，最後才裁切顯示範圍。圖表、選股及回測共用計算基準。 |
| MACD（C06） | 離線輸入 80 根收盤價皆為 100 的日 K，兩線皆為 0，舊 API 欄位卻回 dead。另測前 75 根為 100、末 5 根依序 101 至 105，末兩根柱值皆正（0.4033、0.5201），末根沒有新交叉，仍回 golden。 | [trend.py](../backend/indicators/trend.py#L14) 用 EMA12 減 EMA26 得 DIF，訊號線為 DIF 的 EMA9，柱值為兩線差，不乘 2。歷史起點沿用 C05 決議。[技術篩選](../backend/screening/technical.py#L67) 比較前後兩根判斷金叉。 | [個股 API](../backend/api/get_stock_data.py#L128) 的 latest.macd_crossover 只分上方與其餘情況。[個股頁](../frontend/src/components/stock-analysis-view.tsx#L379) 已用序列區分上方、下方與重合。已決定拆成位置（上方／下方／重合）與交叉事件（金叉／死叉／無交叉）兩欄，事件比較前後兩根。舊欄位僅供相容，尚未實作。 |
| RSI14（C07） | 離線測試 15 根收盤連漲、連跌、交替等幅漲跌，末根 RSI 分別為 100、0、50。只有 14 根或連續 80 根平盤時，序列無值，但 latest.rsi 同樣回傳 50。 | [momentum.py](../backend/indicators/momentum.py#L6) 用前 14 次漲跌分別計算平均漲幅與跌幅，至少需 15 根。之後採 Wilder 平滑，前值權重 13/14，本次 1/14。兩個平均都為零時比值無定義。 | [個股頁](../frontend/src/components/stock-analysis-view.tsx#L373) 依序列顯示「—」，[技術篩選](../backend/screening/technical.py#L62) 檢查指標有效性。[API 摘要](../backend/api/get_stock_data.py#L97) 缺值填 50，無法區分缺值與實際中性。已決定所有技術指標無有效數值時 API 回傳 null，前端顯示「—」，不以缺值判斷選股或回測訊號，保留實算的 50。尚未實作。 |
| KD（9,3,3）（C08） | 模擬前 70 根高低收皆 110 元，後 9 根皆 100 元。第 8 根平盤 K=1.95、D=7.15，第 9 根 K=17.97、D=10.76，價格未變卻出現金叉。 | [momentum.py](../backend/indicators/momentum.py#L33) 前 8 根無值。RSV 為收盤價在近 9 根高低區間的百分比位置。K、D 初值 50，各保留前值的 2/3，再依序加入 RSV、當根 K 的 1/3。 | 區間最高等於最低時，現行程式把無法計算的 RSV 填 50，足以觸發[技術篩選的 KD 子條件](../backend/screening/technical.py#L68)。依 C07 決議該根應顯示缺值，不觸發訊號。已決定（尚未實作）保留前次有效的平滑值，恢復後只比較相鄰且均有效的兩根。 |
| ATR14（C09） | 模擬前 14 根收盤 100 元，接著兩根 105 元，每根高低價為收盤加減 1 元。跳空當根真實波幅為 6 元，第 15、16 根 ATR 分別為 2.2857、2.2653 元。 | [volatility.py](../backend/indicators/volatility.py#L6) 取當根高低差、最高價與前收差的絕對值、最低價與前收差的絕對值三者最大值。第 2 至 15 根平均為初值，之後用（前值 × 13 ＋ 當根真實波幅）÷ 14。 | 與手算及既有 TA-Lib 對照測試相符。前 14 根無值，依 C07 保留缺值。副圖及速查顯示價格單位，未用於計算進場或停損價。 |
| 均量與量比（C10） | 前 9 根成交量皆 1,000，末根 1,496，5／10 根均量為 1,099.2／1,049.6，量比 1.496。末根改為 696 時量比 0.696。 | [volume.py](../backend/indicators/volume.py#L6) 均量含當根，量比為當根量除以前 5 根均量。[API](../backend/api/get_stock_data.py#L129) 先取兩位小數，[速查](../frontend/src/lib/indicator-summary.ts#L72) 再判斷 ≥1.5 或 <0.7。[技術篩選](../backend/screening/technical.py#L126) 使用原值 >1.5。 | 速查會將 1.496 判為放量，0.696 則漏掉縮量。已決定所有指標的計算及條件判斷使用原始精度，僅顯示時四捨五入（尚未實作）。現行量比短資料退回全段均量，前五根均量為零則填 1。依 C07 決議兩者應回 null；基準有效且當根零量時保留 0。 |
| K 線型態（C11） | 測試前一根開 100 收 95，下一根開 94 收 101，辨識為多頭吞噬。再加入 5 根平盤後，該型態移出顯示範圍。 | [pattern.py](../backend/indicators/pattern.py#L21) 用 TA-Lib 預設參數辨識晨星、黃昏星、錘子線、上吊線與多空吞噬，依旗號正負判方向，按時間排序。 | 側欄顯示最近 5 根。[技術選股](../backend/screening/technical.py#L75) 只看當根，有任一偏多型態加 5 分，不抵銷必要條件。型態旗號不代表勝率。 |
| 分時、指數與五檔呈現（C12） | 自選股迷你圖以 100 為參考，測試 99→100、101→100、100→100，三者皆為紅色。全程平盤時線條落在 32 像素高畫布的下緣（y=32）。 | [自選股](../frontend/src/components/watchlist-view.tsx#L22) 依全段價格及參考價縮放。[分時圖](../frontend/src/components/charts/intraday-chart.tsx#L36) 與迷你圖都把末價等於參考價歸為上漲。[五檔](../frontend/src/components/stock/order-book.tsx#L40) 條寬為各檔量除以買賣兩側最大量（分母至少 1），換算百分比取整。 | 已決定全站漲紅、跌綠、平盤灰，全程平盤時迷你圖水平線置中（尚未實作）。五檔買賣方向色不變，量的單位是張。國際指數來源見 S09。K 線高低箭頭以整段資料計算，未隨縮放視窗改變。 |
| 速查判讀（C13） | 前端函式離線測試 4 組。RSI 為 30、70 時中性，29.9、70.1 時提示。量比 0.69、1.5 有提示，0.7、1.49 無提示。 | [indicator-summary.ts](../frontend/src/lib/indicator-summary.ts#L9) 只取和末根同時間的有限指標值。比較收盤與 SMA20、MACD 兩線位置，顯示最近 5 根型態。 | 舊時間的 SMA60 和無效 ATR 均回 null，MACD 兩線相等顯示中性。量比速查 ≥1.5、技術篩選 >1.5，用途不同。精度沿用 C10 決議。 |

## 技術選股與基本面查核

離線查核涵蓋技術選股、基本面篩選、官方報表解析與品質檢查，既有測試共 84 項通過。F09 另以模擬資料重現 R04。

| 技術規則 | 明確公式／門檻（technical.py 行號） | 分數與使用 |
|---|---|---|
| 趨勢 | `Ct>SMA20t>SMA60t`（94） | 通過30分，必須通過 |
| MACD | `DIFt>0` **或** `DIF前<=signal前 且 DIFt>signalt`（67、101） | 通過25分，必須通過 |
| 動能 | `40<=RSI<=70` **或** `K前<=D前 且 Kt>Dt 且 Kt<80`（68、112） | 通過25分，必須通過。[前置檢查](../backend/screening/technical.py#L62) 要求兩組指標皆有效。實測 RSI 缺值而 KD 金叉且 K=22.22，或模擬 RSI=55 而 KD 缺值，皆回 insufficient_data。已決定（尚未實作）：任一有效條件成立即得 25 分。兩項皆有效且皆不成立才判未通過。其餘情況為資料不足。 |
| 量能 | `Vt/前5根均量>1.5`（124） | 通過15分，必須通過 |
| 當根型態 | 當根存在任一 bullish 型態（74、131） | 加5分，可不通過；不補足前四規則 |
| 合計 | score=五項得分相加；passed=前四項全真（138） | 僅 CLI／Python；**沒有接到 `/api/screening` 示範總分**，非勝率 |

| ID／項目 | 來源欄位／位置 | 轉換及公式 | 使用位置 | 待核實事項 |
|---|---|---|---|---|
| F01 四季 EPS | S10.EPS；[screening/fundamental.py:115](../backend/screening/fundamental.py#L115) | 最新損益表期末往回4個連續季度；逐季 EPS>0，**不加總 EPS、不推導 Q4** | 基本面 EPS 卡片、研究條件 | 跨季基本／稀釋 EPS 與股數基準；與 S05 近12個月 EPS 不同 |
| F02 TTM ROE | S10.IncomeAfterTaxes、S11.Equity；[screening/fundamental.py:120](../backend/screening/fundamental.py#L120) | 四個單季合併淨利加總 / ((最早季前一期 Equity+末期 Equity)/2) ×100；門檻>12% | ROE卡片、研究條件 | 合併淨利／合併權益，不是歸母口徑；各期來源完整度；期初期末權益均須正 |
| F03 月營收 YoY | S13；[screening/fundamental.py:131](../backend/screening/fundamental.py#L131)、`:196` | (當月revenue/去年同月revenue−1)×100；最新3個連續所屬月都>0%；另輸出最新6個日曆月含缺值 | 成長研究條件、六個月表；顯示億元=元/1e8 | 去年同期必須>0、當期不得負；不是3月加總YoY，非來源內建成長率 |
| F04 年度 F-score 輸入 | S10/S11/S12/S21；[screening/fundamental.py:143](../backend/screening/fundamental.py#L143) | 以最新損益期末決定最近完整年度，非12月則往前1年；本年與前年度損益各加4個單季，CFO取各年度12/31；資產需再前一期；長債=非流動公司債+借款+租賃 | 九項表、總分；完整分數>=6為研究門檻 | 產業含金融／保險／證券／金控時拒用F-score；補充只限指定股票年度，不從股本變化猜是否發行 |
| F05 官方金額／股權證據 | S15；[official.py:91](../backend/data_service/sources/official.py#L91)、`:108`、`:158` | 無維度期末 TWD 負債，value=Decimal(移除逗號文字)×10^scale，需整數；tag 為 LongtermBorrowings／NoncurrentPortionOfNoncurrentBondsIssued／NoncurrentFinanceLeaseLiabilities；普通股維度另允許負號 | 官方查核 raw records；保留本年／前年12/31負債、兩年普通股明細 | 驗證公司、年度、Consolidated report；僅支援兩種數字format；部分／歧義保持null，不等同全份財報正確 |
| F06 官方普通股變動 | [official.py:138](../backend/data_service/sources/official.py#L138) | opening Equity(1/1)+ChangesInEquity=closing Equity(12/31)；明確正 IssueOfShares 事件→equity_issued=true；缺事件不回false | audit 的 equity_evidence，不自動改 F-score | 淨變動零／勾稽相符均不能證明無發行；需完整普通股維度及公司附註 |
| F07 FinMind／官方比對 | [audit_financials.py:18](../backend/api/audit_financials.py#L18) | LongtermBorrowings↔noncurrent_borrowings、BondsPayable↔noncurrent_bonds；同股票／期末恰一筆且 `==` 才 matched；未比租賃 | 逐公司 JSONL、`.exceptions.json`；預設間隔6秒，429/503／路由過時停止並列remaining | 精確等值不接受精度差；只兩個科目，不是完整長債／整份財報認證；輸出用w會覆蓋同名檔，執行前須選好路徑 |
| F08 人工精度比對 | S20；[fundamental_quality.py:146](../backend/screening/fundamental_quality.py#L146) | round_half_up(來源值/precision) 與 reference_value/precision 等值；缺／重複／不符→問題 | quality.checks→依賴科目阻擋 | reference_value 須對齊precision；沒有自動審核新增人工參考的basis/unit，不能只核數字 |
| F09 新鮮度與阻擋 | [fundamental_quality.py:113](../backend/screening/fundamental_quality.py#L113)、[screening/fundamental.py:86](../backend/screening/fundamental.py#L86) | 只用 published_on<=查詢end的人工／自動公告；latest_period<公告period→pending_update；rule依 table/period/field 掛品質問題、清 condition_met | 品質CLI、基本面warning／verdict | at_least_announced/reviewed_period不是全市場最新保證；模擬 2409 的損益公告查詢失敗，EPS、ROE 仍符合門檻；另測月營收公告失敗，YoY 仍符合門檻（見 R04）。已決定保留數值，暫停依賴失敗公告的評分，其他條件照常計算（尚未實作）；歷史修訂與公告可得時間未完整保存 |

| 訊號 ID | 實際公式／成立條件 | 欄位來源／待核實 |
|---|---|---|
| positive_roa | NIy/A0y>0 | S10＋S11；期初資產正 |
| positive_cfo | CFOy/A0y>0 | S12全年＋S11 |
| improving_roa | NIy/A0y>NIp/A0p | 兩年各自期初資產，不是平均資產ROA |
| cash_exceeds_profit | CFOy>NIy | 同年同合併口徑；不是中期累計比單季 |
| lower_leverage | Dy/((A0y+A1y)/2)<Dp/((A0p+A1p)/2) | S21長債＋S11平均資產 |
| improving_liquidity | CAy/CLy>CAp/CLp | CurrentAssets/CurrentLiabilities；CL正 |
| no_equity_issued | 本年 equity_issued 明確為 false | 只S21人工事實；unknown不是false |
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
| `/api/market/news` | 2026-12-28 用 feedparser 讀取[中央社財經 RSS](https://feeds.feedburner.com/rsscna/finance) 取得 20 則，首筆 15:10:43 +08:00。 | 現行僅示範標題。建議保留發布時間、標題、出處及原文連結，與 S16 官方公告分流。 | 限符合[中央社訂閱規範](https://www.cna.com.tw/about/rss.aspx)的個人或非營利組織非商業使用，標明中央通訊社。財經快訊不保證涵蓋全市場。 |
| `/api/stock/[ticker]/news` | FinMind SDK taiwan_stock_news 查 2026-12-24，2330 回 32 筆、6488 回 2 筆。 | 現行只將公司名稱插入示範新聞。免費單股查詢指定 stock_id、start_date，回傳 date、stock_id、link、source、title。 | 實測指定跨日 end_date 遭拒，省略代碼整批查詢也遭拒。按需逐日查詢並快取，日期字串未附時區，須核實後再轉 ISO 時間。 |
| `/api/stock/[ticker]/chip` 法人及融資券 | 2026-12-24 台積電外資及陸資（不含外資自營商）+3,014,681 股、投信 +134,312 股、自營商 +652,926 股。台積電融資 27,570 張（−418）、融券 19 張（+3）；環球晶融資 7,925 張（−100）、融券 0 張（不變）。 | 現行忽略代碼。單股用 FinMind SDK taiwan_stock_institutional_investors、taiwan_stock_margin_purchase_short_sale。批次取 [TWSE 法人](https://www.twse.com.tw/rwd/zh/fund/T86?date=20261224&selectType=ALL&response=json)、[融資券](https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date=20261224&selectType=ALL&response=json)、[TPEx 法人](https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading)、[融資券](https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance)。 | 台積電三類法人及兩檔融資券均與 SDK 一致。法人原始股數換張，普通股每千股一張，自營合併自行及避險。上櫃法人回傳 12-28、融資券 12-24，分開標日，不能跨日比對。 |
| 千張大戶持股比例 | 2026-12-24 台積電 84.09%、環球晶 64.11%。 | [集保股權分散表](https://opendata.tdcc.com.tw/getOD.ashx?id=1-5) 一次回傳 70,788 筆資料。清除代號尾端空白，取持股分級 15 的占集保庫存數比例。 | FinMind 免費帳號查持股分級遭拒。比例分母為集保庫存，非總發行股數，依集保資料日期顯示。 |
| `/api/screening` | [示範資料](../frontend/src/lib/mock-data.ts#L102) 固定台積電 92 分，進場 2,480～2,520、停損 2,350。 | [路由](../frontend/src/app/api/screening/route.ts) 直接回傳常數。現行技術評分為 5 分的倍數，基本面另有研究條件。 | [架構規劃](../ARCHITECTURE.md#L147) 列有停損候選規則，尚未定義綜合分數、進場區間及配置。已決定（尚未實作）先分列技術、基本面和籌碼，未定欄位留空，待策略驗證再整合。 |

## 已複查問題

| ID／優先 | 證據位置、觸發條件 | 影響與最小處理方向 | 確定程度 |
|---|---|---|---|
| R01／P1 分時時間 | [個股](../frontend/src/components/stock/intraday-tab.tsx#L39)與[市場](../frontend/src/components/market/intraday-section.tsx#L36) 均用 [formatWallClockEpoch](../frontend/src/lib/utils.ts#L33) 按 UTC 解碼圖表專用時間。 | 此值僅用於圖表顯示，不可當實際 UTC 時刻。 | 現行程式已處理。Node 在台北、紐約及 UTC 三種時區都顯示 09:00。 |
| R03／P2 現價旁漲跌基準不明 | [個股頁](../frontend/src/components/stock-analysis-view.tsx#L365) 顯示「現價 / 漲跌」，未標示比較週期。[自選股](../frontend/src/components/watchlist-view.tsx#L70) 固定查日 K。 | C04 離線重現同一末價切換週期後漲跌反向。只有一根時也會顯示為平盤。 | 建議個股標題與自選股統一用當日參考價計算日漲跌，圖表另標示相對前一根的週期漲跌。比較基準缺失或無效時顯示「無資料」。 |
| R04／P2 公告抓取失敗未傳入規則阻擋 | [品質檢查](../backend/screening/fundamental_quality.py#L122) 設 can_screen=false，但[條件判斷](../backend/screening/fundamental.py#L99) 未直接檢查公告追蹤的 source_error。 | 用測試資料代入 2409，分別模擬損益及月營收公告失敗。對應規則仍為 calculated_unverified、condition_met=true，整體 passed 仍為 null。此為模擬，與公司實績無關。 | 已決定（尚未實作）保留數值並標示公告查詢失敗，只將依賴該公告確認最新期間的條件設為未知。既有明確過期、數值衝突或資料缺漏仍須阻擋。 |
| R05／P1 行情回空 | [尾端更新](../backend/data_service/sources/adjusted.py) 失敗或回空且有庫存時標記 cache_only，個股與自選股均提示。[技術選股](../backend/api/screen_stock.py#L26) 阻擋非 fresh 資料。 | 已處理回空狀態。非空但不完整的風險見 C01。 | 快取與個股 API 測試通過，尚缺獨立的來源更新時間。 |
| R06／P2 市場頁背景更新失敗 | [市場頁](../frontend/src/components/market-overview-view.tsx#L49) 同時請求總覽和指數，背景更新失敗時跳過 setError。 | Node 離線模擬初次成功、下次指數失敗，背景更新保留舊值且錯誤為 null，手動更新才顯示 offline。 | 已決定全站背景行情更新失敗時保留舊值（尚未實作），標示失敗欄位與上次成功取得時間，成功後清除提示。來源時間另列。未測瀏覽器。 |
| R09／P2 指標起點 | [個股 API](../backend/api/get_stock_data.py#L89) 以顯示區間為計算範圍。 | C05 實測相同末價切換歷史長度，MACD 柱值正負反轉。 | 已決定沿用 C05，先按同一基準計算完整可用歷史，再裁切回傳；尚未實作。 |
| R10／P2 長歷史輸出超限 | [Node 呼叫](../frontend/src/lib/run-python.ts#L16) 使用 execFile 預設緩衝上限。[個股路由](../frontend/src/app/api/stock/%5Bticker%5D/route.ts#L12) 接受 max 日線，例外回 500。 | 離線模擬日 K，執行 get_stock_data.main。250 根輸出 152,439 位元組，2,500 根輸出 1,571,346 位元組，後者觸發 ERR_CHILD_PROCESS_STDIO_MAXBUFFER。測試改用 8 MiB 後可解析全部 2,500 根。 | 僅驗證 Node 至 Python 傳輸。現行日線選單最長 1 年，全部僅供月線。已決定（尚未實作）依 C05 先用完整可用歷史計算，首次只傳顯示區間，向前查看時分頁載入。各頁沿用同一計算起點。 |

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
