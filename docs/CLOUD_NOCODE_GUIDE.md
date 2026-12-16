# WIRE — Macro Sentiment Shield & Circuit-Breaker API

## Cloud, Serverless & No-Code Integration Guide (`WIRE — Macro Sentiment Shield`)

Protect **any HTTP webhook execution pipeline** — including **TradingView**, **TrendSpider**, **PineConnector**, **3Commas**, **WunderTrading**, **Zapier**, **Make.com**, **n8n**, **Cloudflare Workers**, **AWS Lambda**, **Node.js services**, and **custom JSON `POST` webhooks** — from unscheduled macro headline shocks without writing a custom trading engine.

- **Production REST / SSE Base URL:** `https://wire.sovereigngrid.app`
- **Production WebSocket URL:** `wss://wire.sovereigngrid.app/v1/ws`
- **Header-Only Auth (REST & SSE):** `Authorization: Bearer wire_live_YOUR_API_KEY` or `X-API-Key: wire_live_YOUR_API_KEY`
- **Plan Anti-Sharing Limits:**
  - **Standard:** `1` shared concurrent stream (WS + SSE combined) · `60` REST req/min
  - **Pro:** `3` shared concurrent streams (WS + SSE combined) · `180` REST req/min
  - **Firm:** `5` shared concurrent streams (WS + SSE combined) · `300` REST req/min
- **Companion Guides:** [How-To-Use & Dashboard Guide](./HOW_TO_USE_AND_DASHBOARD_GUIDE.md) | [Troubleshooting & FAQ Guide](./TROUBLESHOOTING_AND_FAQ.md) | [Python Quickstart](./PYTHON_QUICKSTART.md) | [NinjaTrader 8 / C# Guide](./NINJATRADER8_CSHARP_GUIDE.md) | [Cloud SDK Reference](../sdk/cloud/README.md) | [OpenAPI 3.1.0 Spec](../sdk/cloud/openapi_v1.yaml)

---

## Universal Webhook Architecture (Connects to Any HTTP Webhook)

WIRE operates as a **payload-agnostic macro risk gate** between any signal generator and any execution destination. It never forces a proprietary broker JSON schema or restricts you to a closed list of platforms:

```text
Any Incoming Webhook       WIRE Decision Layer         Any Outgoing Webhook
--------------------       -------------------         --------------------
TradingView / TrendSpider  -> Relay / GET /v1/status -> 200 OK (Forward Raw)
PineConnector / 3Commas       (trading_allowed===true    (PineConnector /
Zapier / Make.com / n8n        || shield_paused===true)   WunderTrading /
Custom JSON POST Signal                 │                 Custom Broker API)
                                        ▼ (RED_LOCKOUT & Not Paused)
                                 HTTP 423 Locked
                              (Entry Safely Blocked)
```

- **Payload-Agnostic Pass-Through:** Your relay checks `GET https://wire.sovereigngrid.app/v1/status` using your header API key (`Authorization: Bearer ...` or `X-API-Key: ...`). When `trading_allowed === true || shield_paused === true`, your incoming JSON body passes downstream untouched with `X-WIRE-Shield-Status: ACTIVE` (or `PAUSED`); during an active unpaused `RED_LOCKOUT`, the gate rejects the entry with **`HTTP 423 Locked`**.
- **Works With Any HTTP Webhook Stack (Examples, Never a Closed List):** Use WIRE with **TradingView**, **TrendSpider**, **PineConnector**, **3Commas**, **WunderTrading**, **Zapier**, **Make.com**, **n8n**, **Cloudflare Workers**, **AWS Lambda**, or any **custom JSON `POST` webhook** (proprietary signal routers, Discord/Telegram execution bridges, or self-hosted FastAPI/Express/Go/Python relays).
- **Options A–E Are Reference Templates:** The Cloudflare Worker, AWS Lambda, Node.js SSE, n8n, and Make.com blueprints below demonstrate this universal pattern out of the box—any HTTP client capable of `GET /v1/status` with a request header can enforce the identical gate in ~5 lines of code.

---

## 1. Architecture Overview

Instead of sending TradingView alerts or no-code signals straight to your broker execution webhook (where a sudden CPI print, emergency central-bank announcement, or geopolitical headline can blow through stops), insert a lightweight **WIRE Trade Gate** in the middle:

```text
TradingView Alert / Bot Signal
          │
          ▼  POST /webhook (JSON order payload)
┌──────────────────────────────────────────────────────────┐
│  WIRE Trade Gate (Cloudflare Worker / Lambda / n8n / Make)│
│                                                          │
│  1. GET https://wire.sovereigngrid.app/v1/status         │
│     (Header: Authorization: Bearer wire_live_YOUR_API_KEY)│
│                                                          │
│  2. Evaluate Gate Rule:                                  │
│     • trading_allowed === true                           │
│       -> Forward to Broker (X-WIRE-Shield-Status: ACTIVE)│
│     • shield_paused === true                             │
│       -> Soft Bypass to Broker                           │
│          (X-WIRE-Shield-Status: PAUSED)                  │
│     • trading_allowed === false && shield_paused !== true│
│       -> Block Entry with HTTP 423 Locked                │
└──────────────────────────────────────────────────────────┘
          │                               │
          ▼ (Allowed / Paused)            ▼ (RED_LOCKOUT)
   Broker / Bot Webhook              HTTP 423 Locked
(https://broker.example.com/webhook)  (Order safely blocked)
```

### Choose Your Integration Pattern

| Option | File | Best For | Transport |
| :--- | :--- | :--- | :--- |
| **Option A — Cloudflare Worker Relay** | [`cloudflare_worker_relay.js`](../sdk/cloud/cloudflare_worker_relay.js) | Ultra-low-latency TradingView-to-broker edge webhook gate with built-in TTL cache | REST (`GET /v1/status`) |
| **Option B — AWS Lambda Entry Gate** | [`aws_lambda_gate.mjs`](../sdk/cloud/aws_lambda_gate.mjs) | AWS shops using Lambda Function URLs or API Gateway (HTTP API v2 / REST API v1) | REST (`GET /v1/status`) |
| **Option C — Node.js SSE Push Relay** | [`wire_sse_relay.mjs`](../sdk/cloud/wire_sse_relay.mjs) | Zero-polling real-time push alerts to Discord, Slack, n8n, or in-process Node.js bots | SSE (`GET /v1/stream`) + REST |
| **Option D — n8n Workflow** | [`n8n_workflow.json`](../sdk/cloud/n8n_workflow.json) | Self-hosted or cloud n8n visual TradingView routing & broker webhooks | REST (`GET /v1/status`) |
| **Option E — Make.com Blueprint** | [`make_blueprint.json`](../sdk/cloud/make_blueprint.json) | No-code Make.com TradingView scenario with built-in router & `423 Locked` response | REST (`GET /v1/status`) |

> **Core Gate Rule (Every Option):** Allow an entry whenever `trading_allowed === true || shield_paused === true`. Block an entry with **HTTP `423 Locked`** only when `trading_allowed === false && shield_paused !== true`.

---

## 2. Option A — Cloudflare Worker TradingView-to-Broker Relay

Source file: [`../sdk/cloud/cloudflare_worker_relay.js`](../sdk/cloud/cloudflare_worker_relay.js) (zero dependencies, ES Module Worker).

The Cloudflare Worker exposes two routes:
- **`POST /webhook`** (or **`POST /`**): Validates optional `X-Webhook-Secret`, checks WIRE `GET /v1/status` (with an in-isolate TTL cache so burst alerts stay well inside your `60` / `180` RPM limit), and either forwards the raw payload to your broker or blocks it with **`HTTP 423 Locked`**.
- **`GET /status`** (or **`GET /health`**): Read-only sanitized status probe for uptime monitors and health checks.

### Step 1: Create `wrangler.toml`

Place a `wrangler.toml` next to `cloudflare_worker_relay.js`:

```toml
name = "wire-trade-gate"
main = "cloudflare_worker_relay.js"
compatibility_date = "2026-01-01"

[vars]
WIRE_BASE_URL = "https://wire.sovereigngrid.app"
WIRE_FAIL_MODE = "closed"   # "open" (default) or "closed"
WIRE_CACHE_TTL_MS = "1500"  # "0" disables in-isolate caching
WIRE_AUTH_MODE = "bearer"   # "bearer" (default) or "x-api-key"
```

### Step 2: Configure Environment Variables & Secrets

Never commit your real API key or broker URL to `wrangler.toml`. Store them as encrypted Wrangler secrets (or via **Cloudflare Dashboard -> Workers & Pages -> your worker -> Settings -> Variables and Secrets**):

```bash
npx wrangler secret put WIRE_API_KEY
# Enter: wire_live_YOUR_API_KEY

npx wrangler secret put DOWNSTREAM_EXECUTION_URL
# Enter: https://broker.example.com/webhook

# Optional: require callers to send X-Webhook-Secret: YOUR_WEBHOOK_SECRET
npx wrangler secret put WEBHOOK_SHARED_SECRET
# Enter: YOUR_WEBHOOK_SECRET
```

| Variable / Secret | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `WIRE_API_KEY` *(Secret)* | Yes | — | Subscriber WIRE API key (`wire_live_YOUR_API_KEY`). |
| `DOWNSTREAM_EXECUTION_URL` *(Secret)* | Recommended | *(empty = dry-run)* | Target broker/bot execution webhook URL. When unset, allowed webhooks return `200` with `action: "allowed_dry_run"`. |
| `WEBHOOK_SHARED_SECRET` *(Secret)* | Optional | *(disabled)* | If set, incoming `POST /webhook` requests must send matching `X-Webhook-Secret` header or receive `401` (`reason: "invalid_webhook_secret"`). *(Note: TradingView native webhooks cannot set custom headers — leave this unset if TradingView calls the Worker directly, or use it when calling from your own relay/n8n/Make.)* |
| `WIRE_BASE_URL` *(Var)* | No | `https://wire.sovereigngrid.app` | Base WIRE API URL (trailing slashes stripped automatically). |
| `WIRE_FAIL_MODE` *(Var)* | No | `open` | Behavior if WIRE is unreachable, returns `401`/`403` (`4003`), or hits `429`: `"open"` forwards (`FAIL_OPEN_BYPASS`); `"closed"` blocks with `423` (`FAIL_CLOSED_BLOCK`). |
| `WIRE_CACHE_TTL_MS` *(Var)* | No | `1500` | In-isolate `GET /v1/status` cache TTL in milliseconds (`"0"` disables caching). Keeps burst alerts well below `60` / `180` RPM. |
| `WIRE_AUTH_MODE` *(Var)* | No | `bearer` | `"bearer"` sends `Authorization: Bearer <key>`; `"x-api-key"` sends `X-API-Key: <key>`. |

![Cloudflare Workers Settings Variables and Secrets reference showing WIRE_API_KEY, DOWNSTREAM_EXECUTION_URL, and WEBHOOK_SHARED_SECRET as encrypted Secrets alongside WIRE_BASE_URL, WIRE_FAIL_MODE, WIRE_CACHE_TTL_MS, and WIRE_AUTH_MODE text variables](../assets/cloud_1_cloudflare_vars.png)

*Figure 1 — Cloudflare Workers **Settings -> Variables and Secrets** reference for `wire-trade-gate` showing encrypted Secrets (`WIRE_API_KEY`, `DOWNSTREAM_EXECUTION_URL`, `WEBHOOK_SHARED_SECRET`) and plain `[vars]` configuration (placeholder values only).*

### Step 3: Deploy the Worker

```bash
npx wrangler deploy
```

Note the deployed Worker URL, e.g. `https://wire-trade-gate.<your-subdomain>.workers.dev`.

### Step 4: Configure Your TradingView Alert

1. In TradingView, open **Create Alert** on your strategy or indicator.
2. Open the **Notifications** tab, enable **Webhook URL**, and paste:
   ```text
   https://wire-trade-gate.<your-subdomain>.workers.dev/webhook
   ```
3. Open the **Settings** tab and set the **Message** field to your broker's JSON order payload, for example:
   ```json
   {
     "symbol": "{{ticker}}",
     "action": "{{strategy.order.action}}",
     "qty": "{{strategy.order.contracts}}",
     "price": "{{close}}",
     "time": "{{timenow}}"
   }
   ```
4. Click **Create**.

![TradingView Create Alert configuration reference showing Webhook URL pointed to https://wire-trade-gate.<your-subdomain>.workers.dev/webhook and sample JSON order payload in Message](../assets/cloud_2_tradingview_alert.png)

*Figure 2 — TradingView **Create Alert** configuration reference routing `NQ1!` order alerts through `https://wire-trade-gate.<your-subdomain>.workers.dev/webhook` with a structured JSON order payload.*

### Step 5: Gate Behavior (`423 Locked`, `shield_paused`, `WIRE_FAIL_MODE`, Forwarding)

Every `POST /webhook` request evaluates `evaluateWireGate(check, failMode)`:

| WIRE State / Condition | Worker HTTP Status | Response `action` | Forwarded to Broker? | Forwarded / Response Headers |
| :--- | :---: | :--- | :---: | :--- |
| **`GREEN_CLEAR`** (`trading_allowed: true`, `shield_paused: false`) | `200` (or `502` if broker fails) | `"forwarded"` (or `"allowed_dry_run"`) | **Yes** | `X-WIRE-Status: GREEN_CLEAR`, `X-WIRE-Shield-Status: ACTIVE`, `X-WIRE-Bias: <bias>` |
| **Shield Paused Soft Bypass** (`shield_paused: true`, even during `RED_LOCKOUT`) | `200` (or `502` if broker fails) | `"forwarded"` (`gate.bypassed_via_pause: true`) | **Yes** | `X-WIRE-Status: <status>`, `X-WIRE-Shield-Status: PAUSED`, `X-WIRE-Bias: <bias>`, plus `X-WIRE-Paused-Until: <ISO-8601>` if set |
| **Active `RED_LOCKOUT`** (`trading_allowed: false`, `shield_paused: false`) | **`423 Locked`** | `"blocked_by_wire"` | **No** | `X-WIRE-Status: RED_LOCKOUT`, `X-WIRE-Shield-Status: ACTIVE` |
| **WIRE Unreachable / `401` / `403` (`4003`) / `429` with `WIRE_FAIL_MODE="open"`** | `200` (or `502`) | `"forwarded"` | **Yes** | `X-WIRE-Status: FAIL_OPEN_BYPASS`, `X-WIRE-Shield-Status: FAIL_OPEN_BYPASS` |
| **WIRE Unreachable / `401` / `403` (`4003`) / `429` with `WIRE_FAIL_MODE="closed"`** | **`423 Locked`** | `"blocked_by_wire"` | **No** | `X-WIRE-Status: FAIL_CLOSED_BLOCK`, `X-WIRE-Shield-Status: FAIL_CLOSED_BLOCK` (plus `Retry-After` if WIRE returned `429`) |

#### Verify with `curl`

```bash
# 1. Check Worker health & WIRE status probe
curl -sS https://wire-trade-gate.<your-subdomain>.workers.dev/status

# 2. Send a test trade webhook (omit -H "X-Webhook-Secret" if WEBHOOK_SHARED_SECRET is unset)
curl -i -X POST https://wire-trade-gate.<your-subdomain>.workers.dev/webhook \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_WEBHOOK_SECRET" \
  -d '{"symbol":"NQ1!","action":"buy","qty":1}'
```

Sample **`HTTP 423 Locked`** response during an active unpaused `RED_LOCKOUT`:

```json
{
  "action": "blocked_by_wire",
  "trading_allowed": false,
  "shield_paused": false,
  "gate": {
    "status": "RED_LOCKOUT",
    "raw_trading_allowed": false,
    "shield_paused": false,
    "paused_until": null,
    "shield_status": "ACTIVE",
    "bypassed_via_pause": false,
    "shock_alert": true,
    "cooldown_remaining_seconds": 285,
    "directional_bias": -0.82,
    "last_headline": "BREAKING: Unexpected emergency central bank rate hike announced",
    "matched_triggers": ["emergency", "rate hike"]
  }
}
```

![Side-by-side curl verification of Cloudflare Worker POST /webhook returning HTTP 200 OK during GREEN_CLEAR versus HTTP 423 Locked (action: blocked_by_wire) during RED_LOCKOUT, plus soft-bypass PAUSED proof](../assets/cloud_3_webhook_200_vs_423.png)

*Figure 3 — Side-by-side `curl -i` verification of `POST /webhook`: `GREEN_CLEAR` returns `HTTP/1.1 200 OK` (`X-WIRE-Shield-Status: ACTIVE`), `RED_LOCKOUT` blocks with `HTTP/1.1 423 Locked` (`action: "blocked_by_wire"`), and soft bypass emits `X-WIRE-Shield-Status: PAUSED`.*

---

## 3. Option B — AWS Lambda Entry Gate

Source file: [`../sdk/cloud/aws_lambda_gate.mjs`](../sdk/cloud/aws_lambda_gate.mjs) (zero dependencies, Node.js 20.x / 22.x ESM).

Compatible out of the box with **AWS Lambda Function URLs**, **API Gateway HTTP API (v2.0)**, and **API Gateway REST API (v1.0)** (including automatic decoding of `event.isBase64Encoded` payloads).

### Step 1: Deploy to AWS Lambda

1. In the **AWS Lambda Console**, click **Create function -> Author from scratch**.
2. Choose runtime **Node.js 20.x** or **Node.js 22.x**.
3. Upload `aws_lambda_gate.mjs` (or bundle it in a `.zip`) and set **Runtime settings -> Handler** to:
   ```text
   aws_lambda_gate.handler
   ```
4. Under **Configuration -> Function URL**, click **Create function URL** (Auth type `NONE` for public TradingView webhooks, or front it with API Gateway).

### Step 2: Configure Environment Variables

Under **Configuration -> Environment variables** (or inject secrets via AWS Secrets Manager):

| Environment Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `WIRE_API_KEY` | Yes | — | Subscriber WIRE API key (`wire_live_YOUR_API_KEY`). |
| `WIRE_BASE_URL` | No | `https://wire.sovereigngrid.app` | Base WIRE API URL. |
| `WIRE_FAIL_MODE` | No | `open` | `"open"` (default, `FAIL_OPEN_BYPASS`) or `"closed"` (`FAIL_CLOSED_BLOCK` -> `423`). |
| `WIRE_CACHE_TTL_MS` | No | `1500` | Warm-container status cache TTL in ms (`"0"` disables warm caching). |
| `WIRE_TIMEOUT_MS` | No | `5000` | Upstream fetch timeout in ms applied to both WIRE `GET /v1/status` and broker `POST` (minimum `500`). |
| `WIRE_AUTH_MODE` | No | `bearer` | `"bearer"` (`Authorization: Bearer`) or `"x-api-key"` (`X-API-Key`). |
| `DOWNSTREAM_EXECUTION_URL` | Recommended | *(empty = dry-run)* | Target broker/bot execution webhook URL (`https://broker.example.com/webhook`). |
| `WEBHOOK_SHARED_SECRET` | Optional | *(disabled)* | If set, validates incoming `X-Webhook-Secret` header (`401` on mismatch). |

### Step 3: Handler Behavior & Routes

`aws_lambda_gate.mjs` mirrors the Cloudflare Worker contract identically:
- **`GET /status`** or **`GET /health`**: Returns `200` (`relay_status: "online"`) or `429` / `503` (`relay_status: "degraded"`).
- **`POST /webhook`** or **`POST /`**:
  - **`RED_LOCKOUT`** (`trading_allowed === false && shield_paused !== true`): Returns **`HTTP 423 Locked`** with `action: "blocked_by_wire"`, `X-WIRE-Status: RED_LOCKOUT`, and `X-WIRE-Shield-Status: ACTIVE`.
  - **`shield_paused === true`**: Soft-bypasses lockout and forwards the original payload to `DOWNSTREAM_EXECUTION_URL` with `X-WIRE-Shield-Status: PAUSED` (and `X-WIRE-Paused-Until` when present).
  - **`GREEN_CLEAR`**: Forwards with `X-WIRE-Shield-Status: ACTIVE`, `X-WIRE-Status: GREEN_CLEAR`, and `X-WIRE-Bias`.
  - **`WIRE_FAIL_MODE`**: On WIRE error/timeout/`401`/`403` (`4003`)/`429`, `"open"` forwards (`FAIL_OPEN_BYPASS`) and `"closed"` blocks with **`423 Locked`** (`FAIL_CLOSED_BLOCK`, forwarding `Retry-After` on `429`).

### Step 4: Test Your Lambda Function URL with `curl`

```bash
# 1. Verify read-only status probe
curl -sS https://<your-lambda-url>.lambda-url.<region>.on.aws/status

# 2. Send a test trade alert through the Lambda gate
curl -i -X POST https://<your-lambda-url>.lambda-url.<region>.on.aws/webhook \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_WEBHOOK_SECRET" \
  -d '{"symbol":"ES1!","action":"sell","qty":2}'
```

---

## 4. Option C — Node.js SSE Push Relay (`GET /v1/stream`)

Source file: [`../sdk/cloud/wire_sse_relay.mjs`](../sdk/cloud/wire_sse_relay.mjs) (zero dependencies, Node.js 18+ / 22+ ESM using native `fetch` + `ReadableStream`).

Use `wire_sse_relay.mjs` when you want **zero-polling, sub-second real-time push** over Server-Sent Events (`GET /v1/stream`) — either as a standalone CLI daemon forwarding lockouts/clears to Discord, Slack, n8n, or a custom webhook, or imported directly as `WireSseClient` inside a Node.js trading bot.

### CLI Usage & Environment Variables

```bash
# 1. One-shot smoke test (REST GET /v1/status + SSE connection_established + state_snapshot)
WIRE_API_KEY="wire_live_YOUR_API_KEY" \
WIRE_BASE_URL="https://wire.sovereigngrid.app" \
  node sdk/cloud/wire_sse_relay.mjs --smoke

# 2. Continuous SSE listener with outbound webhook push relay
WIRE_API_KEY="wire_live_YOUR_API_KEY" \
WIRE_BASE_URL="https://wire.sovereigngrid.app" \
WIRE_WEBHOOK_URL="https://broker.example.com/webhook" \
  node sdk/cloud/wire_sse_relay.mjs
```

| Environment Variable / Flag | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `WIRE_API_KEY` | Yes | — | Subscriber WIRE API key (`wire_live_YOUR_API_KEY`). Exits with code `2` if missing. |
| `WIRE_BASE_URL` | No | `https://wire.sovereigngrid.app` | Base WIRE API URL (`ws://`/`wss://` URLs are automatically normalized). |
| `WIRE_STREAM_URL` | No | `${WIRE_BASE_URL}/v1/stream` | Explicit SSE endpoint override. |
| `WIRE_WEBHOOK_URL` | No | *(disabled)* | Optional outbound webhook URL receiving `POST` JSON `{ event, state, payload }` with headers `X-WIRE-Event`, `X-WIRE-Status`, `X-WIRE-Shield-Status` (`ACTIVE`/`PAUSED`), and `X-WIRE-Paused-Until` (when set). |
| `WIRE_WEBHOOK_ALL_EVENTS` | No | `false` | Set to `"true"` to forward every `macro_event`; by default forwards shock/lockout `macro_event` frames (`shock_alert === true || trading_allowed === false`) and all `cooldown_cleared` frames. |
| `WIRE_FAIL_MODE` | No | `open` | `"open"` or `"closed"` fallback returned by `isTradingSafe()` while disconnected, unhydrated, or after a fatal auth/cap error (active unpaused lockouts are always preserved across brief disconnects). |
| `WIRE_AUTH_MODE` | No | `bearer` | `"bearer"` (`Authorization: Bearer`) or `"x-api-key"` (`X-API-Key`). |
| `--smoke` *(CLI flag)* | No | *(off)* | Verifies REST `GET /v1/status` and SSE `connection_established` + `state_snapshot`, then exits cleanly. |

### SSE Wire Protocol & Built-In Safeguards

1. **Immediate Handshake & Hydration:** Upon connecting to `GET /v1/stream`, WIRE immediately pushes `event: connection_established` (including `plan`, `active_connections`, and `max_connections`) followed by `event: state_snapshot` so the relay knows the exact `GREEN_CLEAR` / `RED_LOCKOUT` state and `shield_paused` / `paused_until` flags before any new headline arrives.
2. **Live Lockout & Instant Clear Events:** `event: macro_event` fires on each scored headline (activating `RED_LOCKOUT` on shock), and `event: cooldown_cleared` immediately resets the gate back to `GREEN_CLEAR` (`cooldown_remaining_seconds: 0`).
3. **15-Second Heartbeats & Idle Watchdog:** WIRE emits `event: heartbeat` every **`15s`** of stream inactivity. `WireSseClient` runs a **`45s`** idle watchdog (`heartbeatTimeoutMs: 45000`) and automatically reconnects with exponential backoff (`1000ms` base up to `30000ms` max, plus up to 25% jitter).
4. **Shield Pause (`shield_paused`):** When `shield_paused: true` arrives on `state_snapshot`, `macro_event`, or `cooldown_cleared`, `isTradingSafe()` returns `true` (while connected and hydrated), `onShieldPauseChanged` fires, and outbound webhooks include `X-WIRE-Shield-Status: PAUSED` (plus `X-WIRE-Paused-Until` if timed).
5. **Shared WS + SSE Concurrency Cap (`4009`):** SSE shares the per-key connection pool with `/v1/ws` (**Standard:** `1`, **Pro:** `3`, **Firm:** `5`). Exceeding the cap returns **HTTP `429`** with header **`X-WIRE-Error-Code: 4009`** (or an SSE `connection_limit_exceeded` frame). `WireSseClient` invokes `onConnectionLimit` and halts reconnecting when `stopOnConnectionLimit: true` (default).
6. **Instant Revocation (`4003`):** If your key is rotated, revoked, or a prepaid pass expires, WIRE pushes `event: auth_revoked` (`code: 4003`) or rejects with HTTP `403` (mapped to `WireApiError.code = 4003`). The relay invokes `onAuthError` and **stops immediately** with exit code `1` (no reconnect spam).

### Programmatic ESM Usage (`WireSseClient`)

```js
import { WireSseClient } from "./sdk/cloud/wire_sse_relay.mjs";

const client = new WireSseClient({
  apiKey: "wire_live_YOUR_API_KEY",
  baseUrl: "https://wire.sovereigngrid.app",
  failMode: "closed",
  onStateChanged: (state) => {
    console.log(state.status, "safe:", state.trading_allowed, "paused:", state.shield_paused);
  },
  onShieldPauseChanged: ({ shield_paused, paused_until }) => {
    console.log("Shield pause changed:", shield_paused, paused_until);
  },
  onAuthError: (err) => console.error("Auth halted:", err.code, err.message),
  onConnectionLimit: (err) => console.error("Stream cap 4009:", err.message),
});

// Fetch last 10 RED_LOCKOUT events (server-side on v3.2.0+, automatic client-side filter on v3.1.0)
const lockouts = await client.getLockouts(10);
console.log("Recent RED_LOCKOUT count:", lockouts.length);

await client.run();
```

---

## 5. Option D — n8n Workflow

Template file: [`../sdk/cloud/n8n_workflow.json`](../sdk/cloud/n8n_workflow.json) (`WIRE — Macro Sentiment Shield — TradingView Trade Gate`).

### Step 1: Import the Workflow

1. Open your n8n workspace and select **Workflows -> Add Workflow**.
2. Click the top-right **... (Menu)** -> **Import from File...** and select `sdk/cloud/n8n_workflow.json`.

### Step 2: Configure Credentials, Headers & Broker URL

1. Open the **WIRE Shield Status** (`httpRequest`) node:
   - Verify URL is `https://wire.sovereigngrid.app/v1/status` (`GET`, timeout `5000`ms, response format `json`).
   - Replace `wire_live_YOUR_API_KEY` in the `Authorization` header (`Bearer wire_live_YOUR_API_KEY`) with your real subscriber key — or switch Authentication to an n8n **Header Auth** credential so the key is stored encrypted.
   - Keep `Accept: application/json`.
2. Open the **Forward to Broker** (`httpRequest`) node:
   - Replace `https://your-broker-or-bot.example.com/webhook` with your real broker/bot execution webhook URL (e.g. `https://broker.example.com/webhook`).
3. Open the **TradingView Webhook** (`webhook`) node, copy the **Production URL** (path: `wire-trade-gate`, method: `POST`), and paste it into your TradingView Alert **Webhook URL**.
4. Toggle the workflow **Active**.

### Step 3: Exact Node Walkthrough & `shield_paused` Soft Bypass

| # | Node Name | Node Type | Exact Configuration / Logic |
| :---: | :--- | :--- | :--- |
| 1 | **TradingView Webhook** | `n8n-nodes-base.webhook` (v2) | Receives `POST` alert JSON on path `wire-trade-gate` with `responseMode: "responseNode"`. |
| 2 | **WIRE Shield Status** | `n8n-nodes-base.httpRequest` (v4.2) | Calls `GET https://wire.sovereigngrid.app/v1/status` with `Authorization: Bearer wire_live_YOUR_API_KEY` and `Accept: application/json` (`5000`ms timeout). |
| 3 | **Allow Trading or Pause Bypass** | `n8n-nodes-base.if` (v2) | Evaluates **OR** (`combinator: "or"`):<br>• `={{ $json.trading_allowed === true }}` (`cond-trading-allowed`)<br>• **OR** `={{ $json.shield_paused === true }}` (`cond-shield-paused`)<br>This ensures a manual **Pause** on the WIRE Shield Control Card cleanly bypasses `RED_LOCKOUT` while keeping your workflow online. |
| 4 | **Forward to Broker** *(True branch)* | `n8n-nodes-base.httpRequest` (v4.2) | `POST`s the original TradingView JSON (`$json.body ?? $json`) to your broker with headers `Content-Type: application/json`, `X-WIRE-Status`, `X-WIRE-Shield-Status` (`PAUSED` if `shield_paused === true`, else `ACTIVE`), and `X-WIRE-Bias`. |
| 5 | **Respond 200 OK** *(after Forward)* | `n8n-nodes-base.respondToWebhook` (v1.1) | Returns HTTP `200` with `X-WIRE-Shield-Status` header and JSON `{ action: "forwarded", trading_allowed: true, status, shield_paused, shield_status, paused_until }`. |
| 6 | **Respond 423 Locked** *(False branch)* | `n8n-nodes-base.respondToWebhook` (v1.1) | Returns **HTTP `423`** with headers `X-WIRE-Status` and `X-WIRE-Shield-Status: ACTIVE`, plus JSON `{ action: "blocked_by_wire", trading_allowed: false, shield_paused: false, status, cooldown_remaining_seconds, directional_bias, last_headline, matched_triggers }`. |

![n8n workflow canvas for n8n_workflow.json showing all 6 nodes with the Allow Trading or Pause Bypass IF node drawer open displaying trading_allowed === true OR shield_paused === true](../assets/cloud_4_n8n_workflow.png)

*Figure 4 — 6-node `n8n_workflow.json` canvas showing the **Allow Trading or Pause Bypass** IF node (`$json.trading_allowed === true` **OR** `$json.shield_paused === true`) routing between **Forward to Broker** (`200 OK`) and **Respond 423 Locked**.*

---

## 6. Option E — Make.com Blueprint

Blueprint file: [`../sdk/cloud/make_blueprint.json`](../sdk/cloud/make_blueprint.json) (`WIRE — Macro Sentiment Shield — TradingView Trade Gate`).

### Step 1: Import the Scenario Blueprint

1. In Make.com, click **Create a new scenario**.
2. Click **More (`...`)** in the bottom toolbar -> **Import Blueprint**.
3. Upload `sdk/cloud/make_blueprint.json` and click **Save**.

### Step 2: Configure Modules & Activate

1. **Module 1 — TradingView Alert Webhook (`gateway:CustomWebHook`)**: Click the module, click **Add** to create a Make Custom Webhook, and copy the generated webhook URL into your TradingView Alert **Webhook URL**.
2. **Module 2 — WIRE GET /v1/status (`http:ActionSendData`)**: Verify URL `https://wire.sovereigngrid.app/v1/status`, method `GET`, `Parse response: Yes`, `Timeout: 5`s, and replace `wire_live_YOUR_API_KEY` in the `Authorization` header (`Bearer wire_live_YOUR_API_KEY`) with your subscriber key.
3. **Module 4 — Forward Signal to Broker (`http:ActionSendData`)**: Replace `https://your-broker-or-bot.example.com/webhook` with your real broker/bot execution webhook URL (e.g. `https://broker.example.com/webhook`).
4. Toggle the scenario **ON** (`instant: true`).

### Step 3: Exact Module & Router Walkthrough (`shield_paused` Soft Bypass)

| Module | Name & Type | Configuration / Filter Logic |
| :---: | :--- | :--- |
| **1** | **TradingView Alert Webhook** (`gateway:CustomWebHook`) | Captures incoming TradingView alert JSON as `{{1}}`. |
| **2** | **WIRE GET /v1/status** (`http:ActionSendData`) | Queries `GET https://wire.sovereigngrid.app/v1/status` with `Authorization: Bearer wire_live_YOUR_API_KEY` and `Accept: application/json`, parsing the JSON response into `{{2.data.*}}`. |
| **3** | **WIRE Shield Gate Router** (`builtin:BasicRouter`) | Evaluates two mutually exclusive filtered routes below: |
| **Route 1 Filter** | **Allow Trading (`GREEN_CLEAR` or `shield_paused: true`)** | **OR** filter:<br>• `{{2.data.trading_allowed}}` `boolean:equal` `true`<br>• **OR** `{{2.data.shield_paused}}` `boolean:equal` `true` |
| **4** | **Forward Signal to Broker** (`http:ActionSendData`) | `POST`s `{{1}}` to your broker with headers `Content-Type: application/json`, `X-WIRE-Status: {{2.data.status}}`, `X-WIRE-Shield-Status: {{if(2.data.shield_paused; "PAUSED"; "ACTIVE")}}`, and `X-WIRE-Bias: {{2.data.directional_bias}}`. |
| **5** | **Respond 200 OK** (`gateway:WebhookRespond`) | Replies HTTP `200` with `X-WIRE-Shield-Status` (`PAUSED` / `ACTIVE`) and JSON `{ "action": "forwarded", "trading_allowed": true, "status": ..., "shield_paused": ..., "shield_status": ... }`. |
| **Route 2 Filter** | **Block Order (`RED_LOCKOUT` & Not Paused)** | **AND** filter:<br>• `{{2.data.trading_allowed}}` `boolean:equal` `false`<br>• **AND** `{{2.data.shield_paused}}` `boolean:notequal` `true` |
| **6** | **Respond 423 Locked (`RED_LOCKOUT`)** (`gateway:WebhookRespond`) | Replies **HTTP `423`** with headers `X-WIRE-Status: {{2.data.status}}` and `X-WIRE-Shield-Status: ACTIVE`, plus JSON `{ "action": "blocked_by_wire", "trading_allowed": false, "shield_paused": false, "status": ..., "cooldown_remaining_seconds": ..., "directional_bias": ..., "last_headline": ... }`. |

![Make.com scenario canvas for make_blueprint.json showing Modules 1-6 around WIRE Shield Gate Router with Route 1 Filter open allowing trading_allowed = true OR shield_paused = true](../assets/cloud_5_make_blueprint.png)

*Figure 5 — 6-module `make_blueprint.json` scenario showing **WIRE Shield Gate Router** and Route 1 OR-filter (`{{2.data.trading_allowed}}` = `true` OR `{{2.data.shield_paused}}` = `true`) alongside Route 2 (`HTTP 423 Locked`).*

---

## 7. OpenAPI v1 Reference & Troubleshooting

### OpenAPI 3.1.0 Specification

Import [`../sdk/cloud/openapi_v1.yaml`](../sdk/cloud/openapi_v1.yaml) directly into **Postman**, **Insomnia**, **Swagger UI**, **Redoc**, **Stoplight**, or OpenAPI client generators. Documented public endpoints:

| Endpoint | Auth | Purpose |
| :--- | :---: | :--- |
| `GET` / `HEAD /health` | Public (none) | Unauthenticated service uptime & `15`-feed health probe (`200` online / `503` degraded post-warmup; `status`, `version`, `engine_seeded`, `healthy_feeds_count`, `total_feeds`, `poll_loop_alive`). |
| `GET /v1/status` | Header-only | Authoritative circuit-breaker gate snapshot (`trading_allowed`, `status`, `cooldown_remaining_seconds`, `directional_bias`, `shield_paused`, `paused_until`, `plan`). |
| `GET /v1/logs` | Header-only | Recent macro events (up to 500; `?status=RED_LOCKOUT&limit=10` queries persistent SQLite `lockout_history` on `v3.2.0+`, `?status=GREEN_SCORED` filters the in-memory ring buffer). |
| `GET /v1/stream` | Header-only | Real-time SSE (`text/event-stream`) with `connection_established`, `state_snapshot`, `macro_event`, `cooldown_cleared`, `15s` `heartbeat`, and `auth_revoked` (`4003`). |
| `GET /v1/ws` | Header (preferred) | Bidirectional WebSocket (`wss://wire.sovereigngrid.app/v1/ws`), client `"ping"` -> `pong`, close codes `4001`, `4003`, `4009`, `1001`. |

### Header-Only REST & SSE Authentication

WIRE enforces **header-only authentication** on all `/v1/*` REST and SSE endpoints:
- `Authorization: Bearer wire_live_YOUR_API_KEY` *(recommended)*
- `X-API-Key: wire_live_YOUR_API_KEY` *(alternative for tools with dedicated API-key headers)*

Passing `?api_key=...` in the URL query string is **disabled** and immediately returns **HTTP `401 Unauthorized`**.

### `v3.1.0` vs. `v3.2.0` Compatibility Notes

1. **Lockout History (`GET /v1/logs?status=RED_LOCKOUT&limit=10`):**
   - **WIRE `v3.2.0+`:** Queries the persistent SQLite `lockout_history` table when `?status=RED_LOCKOUT&limit=10` is passed (survives service restarts and includes `id`, `trigger_family`, and `source_domain`) and filters the in-memory ring buffer for `?status=GREEN_SCORED`.
   - **WIRE `v3.1.0`:** Ignores the `status` query parameter and returns the latest `limit` events unfiltered. `WireSseClient.getLockouts(10)` automatically applies client-side fallback filtering (`event.status === "RED_LOCKOUT" || event.shock_alert === true`). If calling `GET /v1/logs` directly from n8n/Make/custom scripts against `v3.1.0`, request a larger window (e.g., `?limit=50`) and filter `events` where `status === "RED_LOCKOUT" || shock_alert === true`.
2. **Shield Pause Fields (`shield_paused` & `paused_until`):**
   - **WIRE `v3.2.0+`:** Explicitly emits `shield_paused` (`boolean`) and `paused_until` (nullable UTC ISO-8601 timestamp) on `/v1/status`, `/v1/stream`, and `/v1/ws`.
   - **WIRE `v3.1.0`:** Omits `shield_paused` and `paused_until`. All gates in `sdk/cloud/` safely default omitted values to `shield_paused = false` and `paused_until = null`.

### Troubleshooting Status & Error Codes

| Code / Header | Meaning | How to Fix |
| :--- | :--- | :--- |
| **HTTP `401`** (or WS `4001` / `1008`) | Missing API key, typo in key, or key passed in URL query string (`?api_key=...`). | Send `Authorization: Bearer wire_live_YOUR_API_KEY` or `X-API-Key: wire_live_YOUR_API_KEY` in HTTP headers. Remove any `?api_key=` query param. For Cloudflare/Lambda `401` with `reason: "invalid_webhook_secret"`, verify `X-Webhook-Secret` matches `WEBHOOK_SHARED_SECRET`. |
| **HTTP `423 Locked`** *(from your Gate)* | **Working as designed!** WIRE is in an active unpaused `RED_LOCKOUT`, or `WIRE_FAIL_MODE="closed"` triggered during an upstream error. | Inspect the JSON `gate` object (`cooldown_remaining_seconds`, `last_headline`, `matched_triggers`). To intentionally override lockouts during a session without stopping bots, use **Pause / Resume** on your `sovereigngrid.app` WIRE Shield Control Card (`shield_paused: true`). |
| **HTTP `429`** + **`Retry-After`** | Per-key 60-second sliding-window REST rate limit exceeded (**Standard:** `60 req/min`, **Pro:** `180 req/min`, **Firm:** `300 req/min`). | Honor `Retry-After` seconds before retrying. On Cloudflare Workers / AWS Lambda, keep `WIRE_CACHE_TTL_MS` at `"1500"` or higher so alert bursts reuse the cached status snapshot. For zero-polling dashboards/bots, switch to `/v1/stream` (SSE) or `/v1/ws` (WebSocket). |
| **HTTP `429`** + **`X-WIRE-Error-Code: 4009`** (or WS close `4009`) | Shared WS + SSE concurrent session cap reached (**Standard:** `1`, **Pro:** `3`, **Firm:** `5`). | Close idle/duplicate SSE or WebSocket processes (check active count on your `sovereigngrid.app` dashboard) or upgrade from Standard (`1`) to Pro (`3`) or Firm (`5`). |
| **HTTP `403`** / **`4003`** (`auth_revoked`) | API key was rotated, revoked, or a Direct Crypto prepaid pass expired. | **Stop reconnecting immediately** (built into `wire_sse_relay.mjs`). Update `WIRE_API_KEY` to your newly issued key from `sovereigngrid.app` or renew your subscription/pass. |
| **HTTP `502`** *(from Cloudflare / Lambda)* | WIRE allowed the trade, but your downstream `DOWNSTREAM_EXECUTION_URL` returned a non-2xx error or timed out. | Inspect `downstream_status` and `downstream_body` in the gate JSON response and verify your broker webhook URL and payload format. |

---

## 8. Related Guides & Resources

- **[How-To-Use & Dashboard Guide](./HOW_TO_USE_AND_DASHBOARD_GUIDE.md)** — WIRE Shield Control Card (`sovereigngrid.app/dashboard/wire`), soft-bypass Pause/Resume, atomic Key Rotation, and `fail_mode` strategy guidance.
- **[Troubleshooting & FAQ Guide](./TROUBLESHOOTING_AND_FAQ.md)** — Step-1 `/health` diagnostics, `4001`/`4003`/`4009`/`423`/`429` error resolution, SSE heartbeats, proxy/TLS fixes, and billing/tier FAQ.
- **[Python Quickstart Guide](./PYTHON_QUICKSTART.md)** — `WireClient` & `AsyncWireClient` WebSocket/SSE streams, `shield_paused` bypass, and O(1) `is_trading_safe()` entry gate.
- **[NinjaTrader 8 & C# Integration Guide](./NINJATRADER8_CSHARP_GUIDE.md)** — `WIRE_NinjaTrader8_AddOn.zip` (`WireClient.cs`, `WireNT8Bridge.cs`, `WireStatusHUD.cs`, `WireSampleStrategy.cs`) NinjaScript integration and Windows setup.
- **[Cloud, Serverless & No-Code SDK README](../sdk/cloud/README.md)** — Quick reference for all files in `sdk/cloud/`.
- **[OpenAPI 3.1.0 Contract](../sdk/cloud/openapi_v1.yaml)** — Canonical public v1 API schema for Postman, Insomnia, and typed client codegen.
