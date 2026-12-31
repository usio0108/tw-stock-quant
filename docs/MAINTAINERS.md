# CI 與 server 部署

所有 push 都跑 CI：離線測試、image 建置與容器健康檢查。只有 main 的 CI 成功後才會自動部署。

| 項目 | 設定 |
|---|---|
| Runner 名稱 | 使用者註冊的 `genton-server` |
| Runner 標籤 | `self-hosted`、`Linux`、`X64`、`tw-stock` |
| 部署 clone | `/mnt/ssd/self-proj/tw-stock-quant` |
| 建議 runner 目錄 | `/mnt/ssd/self-proj/actions-runners/tw-stock-quant` |
| Compose project | `tw-stock-quant`（固定，沿用 volume） |

## 本機預覽與重新建置

在專案根目錄的 PowerShell 執行以下指令，以 3107 避開 Forge 等服務的 3000：

```powershell
$env:PORT = "3107"
docker compose -p tw-stock-quant up -d --build --wait
docker compose -p tw-stock-quant ps
```

開啟 http://localhost:3107/stock/2330 。修改程式或拉取新版本後，也使用同一條 `up --build` 指令；只重新整理瀏覽器不會更新 image。

`PORT` 控制宿主機映射，容器內仍是 3000，中台仍是 Compose 內網的 8001。PowerShell 的設定只影響目前視窗與子程序，不會修改 server。若要固定本機設定，可在未追蹤的根目錄 `.env` 加入 `PORT=3107`，保留其他既有設定；同名 shell 環境變數優先於 `.env`。

離線檢查可在根目錄執行：

```powershell
uv sync --locked --no-default-groups --group dev
uv run --no-sync pytest -q
docker run --rm --network none --mount "type=bind,src=$PWD/frontend,dst=/checks,readonly" tw-stock-quant:latest node --experimental-strip-types /checks/scripts/check-indicators.mjs
```

## Server 首次設定

使用能操作 Docker 的 genton 帳號，將 repo clone 到部署目錄；runner 安裝目錄與 clone 分開。
如果 repo 是 private，沿用 server 的 Git 驗證方式或設定唯讀 deploy key。

```bash
mkdir -p /mnt/ssd/self-proj
git clone https://github.com/usio0108/tw-stock-quant.git /mnt/ssd/self-proj/tw-stock-quant
cd /mnt/ssd/self-proj/tw-stock-quant
git switch main
git fetch origin main
docker info >/dev/null
docker compose version
```

GitHub repo 的 Settings → Actions → Runners 確認本專案 runner 已註冊、標籤包含 `tw-stock`，
狀態為 Idle。新註冊時使用頁面產生的下載、驗證與 config 指令，加上
`--name genton-server --labels tw-stock`。Token 只在 server 使用。
在該 runner 安裝目錄啟動背景服務：

```bash
sudo ./svc.sh install "$(whoami)"
sudo ./svc.sh start
sudo ./svc.sh status
```

管理頁（網站左下角「管理」）的密碼是 `.env` 的 `ADMIN_PASSWORD`，建議至少 12 個英文字母與數字，不要用 `$` 或引號。沒設就不能登入；改了要執行 `docker compose -p tw-stock-quant up -d` 才會生效。

`.env` 必須有 `FUGLE_API_KEY`，否則個股 K 線端點回 503；也可設定 PORT/BIND_ADDRESS，預設綁 `127.0.0.1:3000`。
同一台 server 上先確認 3000 未被其他服務使用。對外使用 HTTPS reverse proxy 或 SSH tunnel；
公開到外網前先升級 Next.js，16.2.9 在 npm audit 有 critical 告警。

## 部署與驗收

feature branch push 只跑 CI；合併 main 後，CI 通過再交給 `tw-stock` runner。
部署 clone 必須在 main、已追蹤檔案沒有本機修改；workflow fast-forward 到 CI 通過的精確 SHA。
本機 main 超前或分岔時拒絕部署，不覆蓋本機修改或自動降版。
Server 上建置 image 成功後才替換容器；健康檢查失敗不會自動回滾。

```bash
cd /mnt/ssd/self-proj/tw-stock-quant
docker compose -p tw-stock-quant ps
docker compose -p tw-stock-quant logs --tail 100
```

部署後手動打開上市 2330 與上櫃 6488，確認搜尋、K 線與基本面都有資料；容器健康檢查不會驗證外部行情來源。

不要使用 `down -v`，它會刪除正式 SQLite volume。
要重新部署，可在 Actions → Test and deploy stock dashboard → Run workflow 選 main 手動重跑。

## 發布新版

使用者的網站會比對 GitHub main 的版本號，變大才提醒更新。合併值得使用者更新的內容時，在 PR 裡一起改版本：

```bash
uv version --bump minor    # 新功能；修錯誤用 patch
```

這會同時改 `pyproject.toml` 與 `uv.lock`。小修改不用改版本，使用者就不會收到提醒。

## 每日同步與手動回補

清單與市場解析可在根目錄離線驗證：

```bash
uv run python -m backend.data.universe
```

輸出的 `source` 會標示是 `market.db` 還是 `twstock`。新掛牌查不到時先看 `securities-sync` 服務是否成功（`docker compose logs securities-sync`，或查 market.db 的 `fetch_log`），不要靠改後綴猜市場。

`securities-sync` 服務在容器啟動時與每天台北 02:00 從證交所 ISIN 清單更新 `data/market.db`；失敗或觸發安全閥（某市場零股票列、單市場將下架超過 5%）時不改動證券資料，只在 `fetch_log` 記 error。
market.db 是永久資料，和 `cache.db` 一樣放在 `stock-data` volume，同樣不可用 `down -v` 刪除。可手動執行：`docker compose exec -T securities-sync python -m backend.data.securities_sync`。

同一服務接著跑 `daily_prices_sync`，補最近 14 天的官方未還原日行情（約 1 至 2 分鐘）；停機超過 14 天或要更早的歷史，須手動回補：

```bash
docker compose exec -T securities-sync python -m backend.data.daily_prices_sync --from 2025-12-28 --to 2026-12-14
```

接著同步全市場籌碼（`backend.data.chip_sync`，第一次約 2 分鐘），歷史可用 `--from` 回補，一個交易日約 10 秒。千張大戶只有最新一週，停機超過一週就會缺。

再同步最新一季財報（`backend.data.financials_sync`，約 1 分鐘）並做基本面掃描（`backend.screening.fundamental_scan`）。掃描第一次要下載約 240 份年報，約 20 分鐘；結果存 `filing_facts`，同一年度不再下載。

再更新全市場還原日 K（`backend.data.adjusted_prices_sync`）並做技術掃描（`backend.screening.scan`）、每日推薦（`backend.screening.recommend`）與市場環境判斷（`backend.screening.market_context`，約 2 秒）。一檔一次 Fugle 請求，全市場約 50 分鐘，需要 `FUGLE_API_KEY`；當天更新過的會略過，中斷後重跑即可續做。有最新資料的股票不到一半時，掃描會保留上次結果。手動執行：

```bash
docker compose exec -T securities-sync sh -c "python -m backend.data.adjusted_prices_sync; python -m backend.screening.scan; python -m backend.screening.recommend"
```

最後補基本面歷史（`backend.screening.fundamental_history`）：官方只有最新一季財報與最新一月營收，缺的向 FinMind 逐檔補，補完重算名單。先補營收沒有衰退的股票，其餘排後面。全新安裝約 9 小時、沒有 `FINMIND_TOKEN` 約 16 小時後有名單，凌晨 1 點自己停，下一輪接著做；資料齊全時幾乎不發請求。來源查無資料的，30 天後才會再問。進度看管理頁，或 `docker compose logs --tail 20 securities-sync`。

## 模擬交易

`paper-engine` 服務在交易時間每分鐘撮合，還沒開戶時不做任何事。規則與進度見 [模擬交易計畫](reference/paper-trading.md)。目前能開「只買 0050」（`benchmark`）與「投資策略」（`rule`）；開戶後，下一個交易時間會自己買賣：

```bash
docker compose -p tw-stock-quant exec -T paper-engine python -m backend.paper.accounts open benchmark
docker compose -p tw-stock-quant exec -T paper-engine python -m backend.paper.accounts open rule
docker compose -p tw-stock-quant exec -T paper-engine python -m backend.paper.accounts retire benchmark   # 停用，紀錄保留
docker compose -p tw-stock-quant logs --tail 20 paper-engine
```

策略換版後，舊帳戶不再下新單，管理頁會提醒；先 `retire` 再 `open`。

帳本 `data/paper.db` 是永久資料，刪掉無法重建，要和 market.db 一起備份。

## 補歷史資料與驗證

要一次補多年的日行情、法人與融資、本益比與淨值比、還原日 K（回測與事件研究用），在部署目錄執行：

```bash
docker compose -p tw-stock-quant run -d --no-deps --name tw-stock-quant-backfill securities-sync python -m backend.data.backfill --years 5
docker logs --tail 5 tw-stock-quant-backfill    # 看進度
docker stop tw-stock-quant-backfill             # 暫停
docker start tw-stock-quant-backfill            # 接著跑
docker rm tw-stock-quant-backfill               # 全部完成後清掉容器
```

5 年約 11 小時、資料庫約增加 1 GB，請先用 `df -h` 確認空間；01:30–05:00 會自己暫停，讓每日同步先跑。它是獨立的容器，部署新版不會中斷它。重跑只會補沒抓到的；最後一行的 `status` 是 `ok` 才算補齊，`missing` 列出補不到的頁面。還原日 K 只含現在還在交易的股票；已下市的只有官方未還原日行情，回測時要留意存活者偏差。

月營收歷史另外補，資料來自 FinMind，一檔一次請求。`.env` 有 `FINMIND_TOKEN` 時約 4.5 小時，沒有約 8.5 小時；中斷後用 `docker start` 接著跑，已補好的會略過：

```bash
docker compose -p tw-stock-quant run -d --no-deps --name tw-stock-quant-revenue securities-sync python -m backend.data.revenue_history
docker logs --tail 5 tw-stock-quant-revenue     # 看進度
docker rm tw-stock-quant-revenue                # 完成後清掉容器
```

完整財報歷史（2019 年起的損益、資產負債、營業現金流）也來自 FinMind，一檔三次請求，有 `FINMIND_TOKEN` 約 13 小時、沒有約 26 小時，01:30–05:00 會暫停：

```bash
docker compose -p tw-stock-quant run -d --no-deps --name tw-stock-quant-statements securities-sync python -m backend.screening.fundamental_history --all
docker start tw-stock-quant-statements          # 中斷或有錯誤時接著跑，已補好的會略過
docker rm tw-stock-quant-statements             # 完成後清掉容器
```

這兩項的進度都在管理頁。補完後核對還原日 K 有沒有漏日子，再驗證籌碼、技術與月營收訊號（規則見 [訊號驗證](reference/event-study.md)）：

```bash
docker compose -p tw-stock-quant exec -T securities-sync python -m backend.data.price_gaps          # 只檢查
docker compose -p tw-stock-quant exec -T securities-sync python -m backend.data.price_gaps --fix    # 有缺才需要，重抓那些股票
docker compose -p tw-stock-quant exec -T securities-sync python -m backend.events.study
```

`price_gaps` 的結果有三項：`gaps` 是中間漏日子，`short` 是歷史不夠長或整檔沒有，兩者用 `--fix` 補；`no_session` 是官方日行情整天都缺，改用 `daily_prices_sync --from 該日 --to 該日`。Fugle 本來就沒有的股票會一直列在 `short`。

重大訊息（`backend.data.announcements_sync`）、月營收（`backend.data.monthly_revenue_sync`）與每季財報都只有最新一期，不能指定日期回補。停機時間較長時，中間的公告補不回來，所以 market.db 要定期備份。

財報上傳時間只在看個股時抓。不要用 `backend.data.report_uploads_sync` 整批補：來源網站的 `robots.txt` 不允許自動程式。回測時用法定申報期限推估公布日。

檢查有沒有漏抓：

```bash
docker compose exec -T securities-sync python -m backend.data.completeness
```

每個月份與季度、每個市場印一行，`missing` 是缺的公司。每月 10 日前營收還沒公布完，有缺是正常的。財報沒回補過全市場時，幾乎都會列為缺。

中斷後重跑同一指令即可，已定案的日期會略過。輸出 `status` 為 `error` 時看 `errors` 與 `fetch_log`；某市場連續失敗 3 次會停止請求，稍後再重跑。
