# Taiwan Stock Analysis

[繁體中文](README.md) | English

A personal website for viewing and screening Taiwan stocks (TWSE and TPEx). It shows price charts, technical indicators, fundamentals, institutional flows, and news for each stock. Every night it scans the whole market and lists the stocks that meet the screening rules. The website and the other documents are in Traditional Chinese.

> **Disclaimer**: This project is for personal study and research only. It is not investment advice.

## Status

| Status | Content |
|---|---|
| Working | Market overview, stock analysis, watchlist, weekly screening (technical, fundamental, institutional flows), settings, and an admin area with sync status, logs, and a list of data sources (set `ADMIN_PASSWORD` in `.env`) |
| Sample data | "Scores and portfolio" at the bottom of the screening page, labelled as sample data |
| Not built | Combined score, portfolio allocation, Telegram notifications |
| Teammate | Strategy backtesting |

## Install

This project provides the code and the screening strategy, not the data. Each person runs it on their own computer and fetches data with their own keys.

### Windows

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/). You may need to restart the computer.
2. Clone the project with Git, or download the ZIP from GitHub and extract it.
3. Double-click `install.cmd` and follow the prompts, which are in Chinese. It asks for your keys and tests them, creates the passwords, starts the website, and offers to open the paper trading accounts.

The website checks GitHub for a new version every six hours and shows a notice. It does not update by itself. `update.cmd` gets the new version and needs a Git clone. `stop.cmd` stops the app. Both keep your data. Your keys are in `.env`. Do not share that file.

### Mac and Linux

You need Git and [Docker](https://docs.docker.com/get-docker/).

```bash
git clone https://github.com/usio0108/tw-stock-quant.git
cd tw-stock-quant
cp .env.example .env
```

In `.env`, uncomment `FUGLE_API_KEY` and set your key ([free sign-up](https://developer.fugle.tw)). Stock charts and the technical list do not work without it. Then start it:

```bash
docker compose -p tw-stock-quant up -d --build --wait
```

Open http://localhost:3000. The market and stock pages work at once. The first sync takes about one hour to fill the technical list, and then runs every day at 02:00 Taipei time. The fundamental list takes about 9 hours on a new install, or about 16 hours without a free `FINMIND_TOKEN`, because the history is fetched from FinMind one stock at a time.

**Do not run `docker compose down -v`. It deletes all stored history.**

For development, install [uv](https://docs.astral.sh/uv/), Python 3.12 or later, and Node.js 22, then run `uv sync`, `npm --prefix frontend ci`, and `./scripts/dev.sh`. This does not run the daily sync.

## Connect your own AI agent

The website has an MCP endpoint at `/mcp`. Set `MCP_TOKEN` in `.env` (at least 32 characters; create one with `openssl rand -hex 32`), restart the website, and set the same variable on your computer. Then add the endpoint:

```bash
claude mcp add --scope user --transport http tw-stock http://localhost:3000/mcp --header "Authorization: Bearer $MCP_TOKEN"
codex mcp add tw-stock --url http://localhost:3000/mcp --bearer-token-env-var MCP_TOKEN
```

ChatGPT cannot send a custom header. Use `https://<your-host>/mcp/<your-token>` with no authentication instead. That URL is a secret: if it leaks, change `MCP_TOKEN`. Claude and ChatGPT chats connect from the cloud, so the website needs a public HTTPS address.

All stock tools are read-only. The paper-trading tools can place and cancel orders in the AI paper accounts only. That is fake money, and nothing reaches a broker. Your agent sends the data it reads to its AI provider. Do not share the token, because Fugle and FinMind do not allow redistribution.

To chat inside the website, open Settings → AI agent. Choose a cloud model with your own API key (Claude, OpenAI, Gemini, Grok, DeepSeek, or OpenRouter), a local model (Ollama or LM Studio), or your local CLI. For the CLI option, sign in to Claude Code or Codex, then choose the local CLI option and click the search button (尋找). On Mac and Linux, run `node scripts/agent-bridge.mjs` first. This needs Node.js 22. Set `AI_CHAT=off` in `.env` to turn the chat off for everyone.

The full [user manual](docs/manual.md) is in Traditional Chinese.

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
