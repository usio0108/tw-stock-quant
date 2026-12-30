# Taiwan Stock Analysis

[繁體中文](README.md) | English

A personal website for viewing and screening Taiwan stocks (TWSE and TPEx). It shows price charts, technical indicators, fundamentals, institutional flows, and news for each stock. Every night it scans the whole market and lists the stocks that meet the screening rules. The website and the other documents are in Traditional Chinese.

> **Disclaimer**: This project is for personal study and research only. It is not investment advice.

## Status

| Status | Content |
|---|---|
| Working | Market overview, stock analysis, watchlist, weekly screening (technical, fundamental, institutional flows), settings, and an admin area with sync status, logs, and the data reference (set `ADMIN_PASSWORD` in `.env`) |
| Sample data | "Scores and portfolio" at the bottom of the screening page, labelled as sample data |
| Not built | Combined score, portfolio allocation, Telegram notifications |
| Teammate | Strategy backtesting |

## Run it locally

You need Git, [uv](https://docs.astral.sh/uv/), Python 3.12 or later, and Node.js 22.

```bash
git clone https://github.com/usio0108/tw-stock-quant.git
cd tw-stock-quant
uv sync
npm --prefix frontend ci
```

Copy `.env.example` to `.env` and set `FUGLE_API_KEY` ([free sign-up](https://developer.fugle.tw)). Stock charts do not work without it.

```bash
./scripts/dev.sh
```

Open http://localhost:3000. Press Ctrl+C to stop.

You can also use Docker:

```bash
docker compose -p tw-stock-quant up -d --build --wait
```

**Do not run `docker compose down -v`. It deletes all stored history.**

## Connect your own AI agent

The website has a read-only MCP endpoint at `/mcp`. Set `MCP_TOKEN` in `.env` (create one with `openssl rand -hex 32`), restart the website, and set the same variable on your computer. Then add the endpoint:

```bash
claude mcp add --scope user --transport http tw-stock http://localhost:3000/mcp --header "Authorization: Bearer $MCP_TOKEN"
codex mcp add tw-stock --url http://localhost:3000/mcp --bearer-token-env-var MCP_TOKEN
```

Your agent sends the data it reads to its AI provider. Do not share the token, because Fugle and FinMind do not allow redistribution.

## Structure

| Part | Location | Purpose |
|---|---|---|
| Data service | `backend/data_service/` | The only part that fetches external data. Returns raw data |
| Calculation | `backend/indicators/`, `backend/screening/`, `backend/events/` | Indicators, screening, and signal validation |
| Daily sync | `backend/data/` | Updates the database and scans the market at 02:00 Taipei time |
| Frontend | `frontend/` | Next.js website, display only |

Most data sources restrict redistribution. Do not publish or share the database.

## License

[MIT](LICENSE)

Charts use Lightweight Charts™ by [TradingView](https://www.tradingview.com/) (Apache 2.0, Copyright © TradingView, Inc.).
