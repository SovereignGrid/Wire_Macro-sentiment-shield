# WIRE — Macro Sentiment Shield & Circuit-Breaker API

## Cloud, Serverless & No-Code SDK (`WIRE — Macro Sentiment Shield`)

Zero-dependency JavaScript/ESM relays, serverless webhook circuit-breaker gates, no-code automation templates, and the canonical **OpenAPI 3.1.0** specification for **WIRE — Macro Sentiment Shield & Circuit-Breaker API**.

Default production endpoint: `https://wire.sovereigngrid.app` (override via `WIRE_BASE_URL` for local or staging testing).

---

## Contents

| File | Runtime / Platform | Purpose |
| :--- | :--- | :--- |
| [`openapi_v1.yaml`](./openapi_v1.yaml) | OpenAPI 3.1.0 | Complete public v1 API contract (`/health`, `/v1/status`, `/v1/logs`, `/v1/stream`, `/v1/ws`), `shield_paused` / `paused_until`, tier limits, headers, and error codes. |
| [`wire_sse_relay.mjs`](./wire_sse_relay.mjs) | Node.js 18+ / 22+ (ESM) | Zero-dependency `/v1/stream` SSE client, REST client (`getStatus`, `getLogs`, `getLockouts`), and optional downstream webhook relay. |
| [`cloudflare_worker_relay.js`](./cloudflare_worker_relay.js) | Cloudflare Workers | TradingView-to-broker edge webhook gate with `HTTP 423 Locked` on `RED_LOCKOUT`, `shield_paused: true` bypass (`X-WIRE-Shield-Status: PAUSED`), TTL cache, `fail_mode`, and `429 Retry-After`. |
| [`aws_lambda_gate.mjs`](./aws_lambda_gate.mjs) | AWS Lambda (Node 20+ / 22+ ESM) | Serverless webhook gate for Lambda Function URLs and API Gateway (HTTP API v2 & REST API v1) with identical `423` lockout, `shield_paused` bypass, `fail_mode`, and `429 Retry-After` behavior. |
| [`n8n_workflow.json`](./n8n_workflow.json) | n8n | Importable TradingView -> WIRE `GET /v1/status` -> IF (`trading_allowed === true \|\| shield_paused === true`) -> Broker / `423 Locked` workflow. |
| [`make_blueprint.json`](./make_blueprint.json) | Make.com | Importable TradingView -> WIRE `GET /v1/status` -> Router (`GREEN_CLEAR` / `shield_paused: true` vs `RED_LOCKOUT` `423`) scenario blueprint. |

---

## Authentication, Tier Limits & Protocol Rules

- **Header-Only Auth:** Always authenticate with `Authorization: Bearer wire_live_YOUR_API_KEY` or `X-API-Key: wire_live_YOUR_API_KEY`. Never pass API keys in URL query strings on REST or SSE endpoints.
- **Tier Limits:**
  - **Standard:** `1` shared concurrent stream (WS + SSE combined), `60` REST requests / minute.
  - **Pro:** `3` shared concurrent streams (WS + SSE combined), `180` REST requests / minute.
  - **Firm:** `5` shared concurrent streams (WS + SSE combined), `300` REST requests / minute.
- **Shield Pause Override (`shield_paused` & `paused_until`):**
  - If `trading_allowed === false` **and** `shield_paused !== true`, gates reject incoming orders with **HTTP `423 Locked`**.
  - If `shield_paused === true`, gates cleanly bypass any lockout and forward orders to the broker with header **`X-WIRE-Shield-Status: PAUSED`** (and `X-WIRE-Paused-Until` when a UTC ISO-8601 expiry timestamp is present).
- **Error & Close Codes:**
  - `401` / `4001` (or `1008` on `v3.1.0` WebSockets): Invalid or missing API key.
  - `403` / `4003` (`auth_revoked`): API key revoked or pass expired — halt reconnect loops immediately.
  - `429` + `X-WIRE-Error-Code: 4009` (or WS close `4009`): Shared WS + SSE concurrent session cap reached.
  - `429` + `Retry-After`: Sliding-window REST rate limit exceeded — honor `Retry-After` seconds before retrying.
- **Lockout History (`GET /v1/logs?status=RED_LOCKOUT&limit=10`):**
  - WIRE `v3.2.0+` queries the persistent SQLite `lockout_history` table server-side (survives restarts; includes `id`, `trigger_family`, and `source_domain`) and filters the in-memory ring buffer for `?status=GREEN_SCORED`.
  - WIRE `v3.1.0` ignores `?status=` and returns recent events unfiltered; `WireSseClient.getLockouts(10)` automatically applies client-side fallback filtering.

---

## 1. OpenAPI 3.1.0 Specification (`openapi_v1.yaml`)

Import `openapi_v1.yaml` into Swagger UI, Redoc, Postman, Insomnia, Stoplight, or OpenAPI code generators to explore and generate typed clients for **WIRE — Macro Sentiment Shield & Circuit-Breaker API**.

Documented public endpoints:
- `GET` & `HEAD /health` (`200` online / `503` degraded post-warmup, aggregate `15`-feed telemetry)
- `GET /v1/status`
- `GET /v1/logs` (`?status=RED_LOCKOUT&limit=10`)
- `GET /v1/stream` (SSE `text/event-stream`, `15s` keepalive heartbeats)
- `GET /v1/ws` (WebSocket upgrade, close codes `4001`, `4003`, `4009`)

---

## 2. Node 18+/22+ SSE Relay (`wire_sse_relay.mjs`)

Run directly as a CLI listener or import `WireSseClient` in your Node.js service:

```bash
# One-shot smoke test (REST /v1/status + SSE connection_established + state_snapshot)
WIRE_API_KEY="wire_live_YOUR_API_KEY" \
WIRE_BASE_URL="https://wire.sovereigngrid.app" \
  node wire_sse_relay.mjs --smoke

# Continuous SSE listener with outbound webhook relay (Discord/Slack/n8n/custom)
WIRE_API_KEY="wire_live_YOUR_API_KEY" \
WIRE_BASE_URL="https://wire.sovereigngrid.app" \
WIRE_WEBHOOK_URL="https://hooks.example.com/wire-alerts" \
  node wire_sse_relay.mjs
```

Library usage:

```js
import { WireSseClient } from "./wire_sse_relay.mjs";

const client = new WireSseClient({
  apiKey: "wire_live_YOUR_API_KEY",
  baseUrl: "https://wire.sovereigngrid.app",
  onStateChanged: (state) => {
    console.log(state.status, "paused:", state.shield_paused, "safe:", state.trading_allowed);
  },
});

const recentLockouts = await client.getLockouts(10);
console.log("Recent RED_LOCKOUT events:", recentLockouts.length);
await client.run();
```

---

## 3. Cloudflare Worker Webhook Gate (`cloudflare_worker_relay.js`)

Sits between TradingView alerts and your broker webhook endpoint.

1. Point `main = "cloudflare_worker_relay.js"` in your `wrangler.toml`.
2. Store secrets using Wrangler (never commit real API keys):
   ```bash
   wrangler secret put WIRE_API_KEY
   wrangler secret put DOWNSTREAM_EXECUTION_URL
   wrangler secret put WEBHOOK_SHARED_SECRET
   ```
3. Configure non-secret variables in `wrangler.toml`:
   ```toml
   [vars]
   WIRE_BASE_URL = "https://wire.sovereigngrid.app"
   WIRE_FAIL_MODE = "closed"   # "open" (default) or "closed"
   WIRE_CACHE_TTL_MS = "1500"
   ```
4. Point TradingView alerts to `POST https://<your-worker>.workers.dev/webhook` (or `POST /`) and monitor health via `GET /status`.

---

## 4. AWS Lambda Webhook Gate (`aws_lambda_gate.mjs`)

Drop-in zero-dependency **Node 20+/22+ ESM** Lambda function compatible with AWS Lambda Function URLs, API Gateway HTTP API (v2.0), and REST API (v1.0).

1. Create a Node.js 20.x or 22.x Lambda function with handler `aws_lambda_gate.handler`.
2. Configure environment variables (or inject from AWS Secrets Manager):
   - `WIRE_API_KEY`: `wire_live_YOUR_API_KEY`
   - `WIRE_BASE_URL`: `https://wire.sovereigngrid.app`
   - `WIRE_FAIL_MODE`: `closed` (or `open`, default)
   - `WIRE_CACHE_TTL_MS`: `1500`
   - `DOWNSTREAM_EXECUTION_URL`: `https://your-broker-or-bot.example.com/webhook`
   - `WEBHOOK_SHARED_SECRET`: *(optional)* shared secret checked against `X-Webhook-Secret`
3. Send TradingView POST webhooks to your Lambda Function URL (`/webhook` or `/`). Locked orders receive `HTTP 423 Locked`; paused shields bypass lockout and forward with `X-WIRE-Shield-Status: PAUSED`.

---

## 5. n8n Workflow (`n8n_workflow.json`)

1. In n8n, open **Workflows -> Import from File** and select `n8n_workflow.json`.
2. Open the **WIRE Shield Status** HTTP Request node and replace `wire_live_YOUR_API_KEY` in the `Authorization` header with your real subscriber key (or bind an n8n Header Auth credential).
3. Open the **Forward to Broker** HTTP Request node and replace `https://your-broker-or-bot.example.com/webhook` with your execution URL.
4. Activate the workflow and point TradingView alerts to the generated **TradingView Webhook** URL.

---

## 6. Make.com Scenario Blueprint (`make_blueprint.json`)

1. In Make.com, create a new Scenario, click **More (...) -> Import Blueprint**, and upload `make_blueprint.json`.
2. Click Module 1 (**TradingView Alert Webhook**) to create/attach your Make Custom Webhook URL.
3. Click Module 2 (**WIRE GET /v1/status**) and replace `wire_live_YOUR_API_KEY` in the `Authorization` header with your subscriber key.
4. Click Module 4 (**Forward Signal to Broker**) and set your broker/bot execution webhook URL.
5. Turn the scenario **ON**. Orders arriving during `GREEN_CLEAR` or `shield_paused: true` forward with `X-WIRE-Shield-Status: ACTIVE` / `PAUSED`; orders during active unpaused `RED_LOCKOUT` receive `HTTP 423 Locked`.
