![WIRE — Macro Sentiment Shield](../assets/wire-wordmark-light.png)

# WIRE — Macro Sentiment Shield & Circuit-Breaker API: Troubleshooting & FAQ Guide

- **API Release:** `v3.2.0` (`WIRE/3.2.0`)
- **REST & SSE Base URL:** `https://wire.sovereigngrid.app`
- **WebSocket Stream URL:** `wss://wire.sovereigngrid.app/v1/ws`
- **Subscriber Dashboard:** `https://sovereigngrid.app/dashboard/wire`
- **Support Contact:** `info@sovereigngrid.app`
- **Companion Guides & Specs:**
  - [How to Use & Dashboard Guide](./HOW_TO_USE_AND_DASHBOARD_GUIDE.md)
  - [Python & Quant Quickstart](./PYTHON_QUICKSTART.md)
  - [NinjaTrader 8 & C#/.NET Guide](./NINJATRADER8_CSHARP_GUIDE.md)
  - [Cloud, Serverless & No-Code Guide](./CLOUD_NOCODE_GUIDE.md)
  - [OpenAPI 3.1.0 Specification (`openapi_v1.yaml`)](../sdk/cloud/openapi_v1.yaml)

---

## 1. Step 1 — Unauthenticated Public Health Check (`GET /health`)

Before debugging API keys, bots, or webhook relays, verify that your machine can reach WIRE and that the upstream `15`-feed macro engine is online. `GET /health` (and `HEAD /health`) requires **no authentication**.

### Linux / macOS (`curl`)

```bash
curl -i https://wire.sovereigngrid.app/health
```

### Windows PowerShell (`Invoke-RestMethod` or `curl.exe`)

```powershell
# PowerShell native JSON output
Invoke-RestMethod -Uri "https://wire.sovereigngrid.app/health"

# Or raw headers + JSON via curl.exe
curl.exe -i https://wire.sovereigngrid.app/health
```

### Expected Healthy Response (`HTTP 200 OK`)

```json
{
  "status": "online",
  "service": "WIRE",
  "version": "3.2.0",
  "timestamp": "2026-12-13T05:00:00Z",
  "engine_seeded": true,
  "seeded_feeds_count": 15,
  "healthy_feeds_count": 15,
  "total_feeds": 15,
  "uptime_seconds": 86400.5,
  "last_poll_ts": 1797138000.2,
  "poll_loop_alive": true,
  "total_304_not_modified": 12450,
  "total_events_24h": 342
}
```

### Diagnostic Decision Tree

```text
GET https://wire.sovereigngrid.app/health
   │
   ├── HTTP 200 + status="online" + 15/15 feeds + poll_loop_alive=true
   │      └─> WIRE backend is healthy. Issue is auth (4001/4003),
   │          stream cap (4009), rate limit (429), proxy/TLS, or gate.
   │
   ├── HTTP 503 + status="degraded" (0 healthy feeds or loop down)
   │      └─> Engine degraded post-warmup. Monitor recovery & fail_mode:
   │          "closed" blocks entries; "open" permits entries unless
   │          an unexpired local RED_LOCKOUT timer is still active.
   │
   └── Connection Timeout / DNS Failure / TLS Handshake Error
          └─> Local network issue: check DNS, TCP 443 firewall,
              antivirus HTTPS inspection, or HTTPS_PROXY (Section 5).
```

---

## 2. Master Error-Code Resolution Matrix & Playbooks

### Quick Diagnostic Matrix

| Code | Transport & Wire Signal | Meaning | SDK / HUD Behavior | Exact Fix |
| :--- | :--- | :--- | :--- | :--- |
| **`4001`** / **`1008`** / **`401`** | WS close `4001` (`1008` on `v3.1.0`), `auth_error` frame, or REST/SSE HTTP `401` | Missing/invalid key, whitespace typo, `?api_key=` query param, or Cloud `WEBHOOK_SHARED_SECRET` mismatch | Halts reconnect loop (`WireAuthError` / `OnAuthError`). NT8 HUD: `STATUS: AUTH ERROR (4001)`. | Use header auth (`Authorization: Bearer` or `X-API-Key`), trim whitespace, remove `?api_key=`, or match `X-Webhook-Secret`. |
| **`4003`** / **`403`** | WS close `4003`, `auth_revoked` frame, or REST/SSE HTTP `403` | Key rotated/revoked, Whop canceled, or 365-day Direct TRON TRC-20 USDT pass expired (`pass_expired`) | **Halts reconnect immediately** (`WireAuthError(4003)` / `OnAuthError`). NT8 HUD: `STATUS: AUTH ERROR (4003)`. | Never tight-loop reconnect. Renew or copy replacement key at `sovereigngrid.app/dashboard/wire`, update `WIRE_API_KEY`, restart. |
| **`4009`** | WS close `4009`, `connection_limit_exceeded`, or SSE HTTP `429` + `X-WIRE-Error-Code: 4009` | Shared WS + SSE stream cap exceeded (**Standard:** `1`, **Pro:** `3`, **Firm:** `5`) | Fires `on_connection_limit` / `OnConnectionLimitExceeded` and halts (`StopOnConnectionLimit=true`). HUD: `STATUS: AUTH ERROR (4009)`. | Kill duplicate/zombie bots, ensure `close()` / `Dispose()` / `Release()`, share one client per process, or upgrade in place. |
| **`423`** | HTTP `423 Locked` from Cloudflare Worker, AWS Lambda, n8n, or Make.com gate | **Working as designed:** active unpaused `RED_LOCKOUT` or `WIRE_FAIL_MODE="closed"` fallback | Downstream broker `POST` is blocked cleanly (`action: "blocked_by_wire"`). | Inspect `gate` JSON (`cooldown_remaining_seconds`, `matched_triggers`). Use Dashboard **Pause Shield** if trading intentionally. |
| **`429`** | HTTP `429` with `Retry-After` (**without** `X-WIRE-Error-Code: 4009`) | 60s sliding-window REST rate limit exceeded (`60` / `180` / `300 req/min`) | Python raises `WireRateLimitError` unless `retry_on_429=True`; C# throws `WireApiException(429)`. | Honor `Retry-After`, set `WIRE_CACHE_TTL_MS="1500"`+ on edge workers, and switch tick polling to WS/SSE + `is_trading_safe()`. |
| **`502`** | HTTP `502` from Cloudflare Worker or AWS Lambda gate | WIRE allowed the trade, but `DOWNSTREAM_EXECUTION_URL` returned non-2xx or timed out | Gate JSON includes `downstream_status` and `downstream_body`. *(Note: `wire_error_code: 502` means Worker failed to reach WIRE.)* | Check broker webhook URL, SSL cert, auth token, and expected JSON payload schema. |
| **`1001`** | WS close `1001` (`Going Away`) | Graceful WIRE server restart or deployment | Official SDKs reconnect automatically with exponential backoff + jitter (`1s`–`30s`). | No action required; active monotonic lockout timers stay enforced across brief reconnects. |

---

### 2.1 `4001` / `1008` / HTTP `401` — Invalid Key, Query Params, or Secret Mismatch

#### Common Causes

1. **Placeholder or Truncated Key:** Leaving `wire_live_YOUR_API_KEY` in configuration, or copying a key with trailing spaces or a `\r`/`\n` newline in `.env` or Windows `setx`.
2. **Forbidden Query-String Authentication (`?api_key=`):** WIRE enforces **strict header-only authentication** on REST (`/v1/status`, `/v1/logs`) and SSE (`/v1/stream`). Passing `?api_key=...` returns **HTTP `401`** immediately and raises `ValueError` inside the Python SDK (`ws_url` / `sse_url`). Always send headers on `/v1/ws` as well so credentials never appear in proxy logs.
3. **Cloud Relay `WEBHOOK_SHARED_SECRET` Mismatch:** On Cloudflare Workers (`cloudflare_worker_relay.js`) and AWS Lambda (`aws_lambda_gate.mjs`), if `WEBHOOK_SHARED_SECRET` is configured, incoming `POST /webhook` requests without a matching `X-Webhook-Secret` header fail with:
   ```json
   { "action": "rejected", "reason": "invalid_webhook_secret" }
   ```
   *(Reminder: TradingView native alerts cannot set custom HTTP headers — leave `WEBHOOK_SHARED_SECRET` unset when TradingView calls the Worker/Lambda directly.)*

#### Exact Verification Commands (Header-Only Auth)

```bash
# Linux / macOS — Option 1: Authorization Bearer header
curl -i -H "Authorization: Bearer wire_live_YOUR_API_KEY" \
  https://wire.sovereigngrid.app/v1/status

# Linux / macOS — Option 2: X-API-Key header
curl -i -H "X-API-Key: wire_live_YOUR_API_KEY" \
  https://wire.sovereigngrid.app/v1/status
```

```powershell
# Windows PowerShell
Invoke-RestMethod -Uri "https://wire.sovereigngrid.app/v1/status" `
  -Headers @{ "Authorization" = "Bearer wire_live_YOUR_API_KEY" }
```

---

### 2.2 `4003` / HTTP `403` (`auth_revoked` / `pass_expired`) — Instant Disconnect

#### Why `4003` Triggers Immediately

WIRE maintains keys in an in-memory SHA-256 cache and terminates active streams instantaneously (and rejects REST calls with HTTP `403`) whenever:
- You click **Rotate Key** on `https://sovereigngrid.app/dashboard/wire` (the old key is immediately invalidated).
- A subscription is manually revoked or a Whop membership reaches terminal cancellation/deactivation/refund (or `payment.failed` under strict policy).
- An Annual (365-day) Direct TRON (TRC-20) USDT pass reaches `expires_at` (`pass_expired`, checked by WIRE's 10-second expiry sweep).

Active WebSocket and SSE streams receive an `auth_revoked` frame (`code: 4003`) before closing.

#### Why You Must NEVER Tight-Loop Reconnect on `4003`

Every official WIRE SDK halts reconnect loops automatically on `4001`, `1008`, and `4003`:
- **Python (`wire_client.py`):** Fires `on_auth_error(WireAuthError)` and exits `run_ws()` / `run_sse()`. Under `fail_mode="closed"`, `is_trading_safe()` immediately flips to `False`.
- **C# / NT8 (`WireClient.cs` / `WireStatusHUD.cs`):** Fires `OnAuthError`, sets `HasAuthError = true`, stops reconnecting, and renders `STATUS: AUTH ERROR (4003)` on charts.
- **Node.js (`wire_sse_relay.mjs`):** Fires `onAuthError` and exits cleanly with exit code `1`.

**Never** wrap `wire.run_ws()`, `wire.start()`, or `client.Start()` in an outer `while True:` retry loop! Doing so hammers the edge with rejected handshakes, burns CPU, and risks IP rate throttling. Check `last_error` / `HasAuthError` before restarting:

```python
from wire_client import WireAuthError, WireClient

def on_auth_error(err: WireAuthError) -> None:
    print(f"[FATAL AUTH {err.code}] {err.message} — rotate/renew key.")

with WireClient(
    "wire_live_YOUR_API_KEY",
    fail_mode="closed",
    on_auth_error=on_auth_error,
) as wire:
    wire.start(transport="ws")
    wire.wait_until_ready(timeout=5.0)
    if isinstance(wire.last_error, WireAuthError):
        raise SystemExit(1)  # Do NOT retry blindly
```

#### Recovery Steps via Dashboard

1. Sign in to **`https://sovereigngrid.app/dashboard/wire`**.
2. Check your plan status:
   - **If Expired / Canceled:** Renew your Whop subscription or Annual TRON (TRC-20) USDT pass.
   - **If Rotated:** Retrieve the newly minted key from the one-time **Rotate Key** modal (`Cache-Control: no-store`). If you closed the modal without copying it, click **Rotate Key** again (raw keys are SHA-256 hashed and cannot be viewed twice).
3. Update `WIRE_API_KEY` across your Python bots, NinjaTrader 8 environment/properties, Cloudflare Secrets, AWS Lambda env vars, n8n, or Make.com scenarios, then restart your listeners.

![Stacked terminal verification showing single-shot WIRE FATAL AUTH 4003 clean halt under fail_mode='closed' and 18/18 passing pytest cases in test_wire_client.py](../assets/py_5_4003_and_pytest.png)

*Figure 1 — Official SDK `4003` halt proof (`[WIRE FATAL AUTH 4003]` with zero reconnect spam and `is_trading_safe() == False` under `fail_mode="closed"`) alongside `18/18` passing unit tests in `sdk/python/tests/test_wire_client.py`.*

![WIRE Shield Control Card one-time API key rotation modal displaying placeholder wire_live_YOUR_API_KEY, Copy API Key action, 2 disconnected sessions count, and acknowledgement checkbox](../assets/dashboard_rotate_modal.png)

*Figure 2 — Atomic one-time **Rotate Key** modal on `sovereigngrid.app/dashboard/wire` (`Cache-Control: no-store`, immediate `4003` disconnect of old sessions, and explicit copy confirmation before wiping ephemeral UI state).*

---

### 2.3 `4009` — Shared WS + SSE Concurrency Cap Reached

WebSocket (`/v1/ws`) and SSE (`/v1/stream`) connections share one per-key concurrency pool:

| Tier (`plan`) | Shared Concurrent Streams (WS + SSE Combined) |
| :--- | :---: |
| **Standard** | **`1`** active session total |
| **Pro** | **`3`** active sessions total |
| **Firm** | **`5`** active sessions total |

#### How `4009` Signals Across Transports

- **WebSocket (`/v1/ws`):** Sends `{"type":"connection_limit_exceeded","code":4009,...}` and closes with code **`4009`**.
- **SSE (`/v1/stream`):** Rejects the HTTP handshake with **HTTP `429`** and response header **`X-WIRE-Error-Code: 4009`**. All official SDKs inspect `X-WIRE-Error-Code` automatically so `4009` dispatches `WireConnectionLimitError` / `OnConnectionLimitExceeded` (not a generic rate limit) and halts reconnecting when `stop_on_connection_limit=True` / `StopOnConnectionLimit=true`.

#### Detecting Duplicate or Zombie Processes

1. Open **`https://sovereigngrid.app/dashboard/wire`** and check the **Streams** counter (e.g., `1 / 1 (Standard)` or `3 / 3 (Pro)`). Hovering shows the live `active_ws` vs. `active_sse` split.
2. Check for leftover terminals, background `screen`/`tmux` sessions, `systemd` services, Docker containers, or a second NinjaTrader 8 instance using the same key:
   ```bash
   # Linux / macOS: inspect running Python/Node bot processes
   ps aux | grep -E "wire|trading_bot|wire_sse_relay"
   ```
   ```powershell
   # Windows PowerShell: inspect NT8, Python, or Node processes
   Get-Process | Where-Object { $_.ProcessName -match "Ninja|python|node" }
   ```
3. **Always close cleanly:** Use `with WireClient(...) as wire:` / `finally: wire.close()` in Python, `await wire.aclose()` in async Python, `using` / `Dispose()` in C#, and `WireNT8Bridge.Release()` in NT8 `State.Terminated`.
4. **Share one client per process:** Instantiate **one** `WireClient` at process startup and pass it to every strategy, or use `WireNT8Bridge` in NinjaTrader 8.
5. **Need more concurrent streams?** Upgrade `Standard -> Pro (3 streams)` or `Pro -> Firm (5 streams)` at **`https://sovereigngrid.app/dashboard/wire`** with **zero downtime** — your existing API key stays active and limits expand immediately.

---

### 2.4 `423 Locked` — Webhook Gate Block (Working as Designed)

When using Cloudflare Workers (`cloudflare_worker_relay.js`), AWS Lambda (`aws_lambda_gate.mjs`), n8n (`n8n_workflow.json`), or Make.com (`make_blueprint.json`), **`HTTP 423 Locked` is normal protective behavior** confirming WIRE stopped a trade entry during either:
1. An active unpaused **`RED_LOCKOUT`** (`trading_allowed === false && shield_paused !== true`), or
2. **`WIRE_FAIL_MODE="closed"`** triggered during an upstream network timeout, `401`, `403` (`4003`), or `429` (`X-WIRE-Status: FAIL_CLOSED_BLOCK`).

#### Inspecting the `423` JSON Payload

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
    "last_headline": "BREAKING: Emergency rate hike announced",
    "matched_triggers": ["emergency", "rate hike"]
  }
}
```

#### Intentionally Trading Through a Session (`Pause Shield`)

If you want webhook gates and connected bots to trade through a scheduled event without stopping processes:
1. Open **`https://sovereigngrid.app/dashboard/wire`** and click **Pause Shield** (`2h`, `24h`, or `Until Resumed`).
2. WIRE sets `shield_paused: true` on your key (**zero `4003` disconnects**).
3. Gates allow entries and annotate forwarded payloads with **`X-WIRE-Shield-Status: PAUSED`** (plus `X-WIRE-Paused-Until` when timed). Click **Resume Shield** anytime to re-arm immediately.

![Side-by-side curl verification of Cloudflare Worker POST /webhook returning HTTP 200 OK during GREEN_CLEAR versus HTTP 423 Locked (action: blocked_by_wire) during RED_LOCKOUT, plus soft-bypass PAUSED proof](../assets/cloud_3_webhook_200_vs_423.png)

*Figure 3 — Side-by-side `POST /webhook` verification showing `HTTP 200 OK` (`X-WIRE-Shield-Status: ACTIVE`) during `GREEN_CLEAR`, `HTTP 423 Locked` (`action: "blocked_by_wire"`) during `RED_LOCKOUT`, and `X-WIRE-Shield-Status: PAUSED` during soft bypass.*

---

### 2.5 `429 Too Many Requests` — REST Sliding-Window Rate Limit

WIRE enforces a 60-second sliding-window REST rate limit per API key:
- **Standard:** `60` REST req/min
- **Pro:** `180` REST req/min
- **Firm:** `300` REST req/min

#### Distinguishing Rate-Limit `429` vs. SSE Cap `4009`

| Signal | REST / Stream Rate Limit (`429`) | SSE Concurrency Cap (`4009`) |
| :--- | :--- | :--- |
| **HTTP Status** | `429 Too Many Requests` | `429 Too Many Requests` |
| **`X-WIRE-Error-Code` Header** | **Absent** | **`X-WIRE-Error-Code: 4009`** |
| **Rate-Limit Headers** | `Retry-After`, `X-RateLimit-Limit`, `X-RateLimit-Remaining` | `detail` cites concurrent stream limit |

#### How to Fix `429`

1. **Honor `Retry-After`:** Sleep at least `Retry-After` seconds before retrying. In Python, pass `retry_on_429=True` (`wire.get_status(retry_on_429=True)`).
2. **Keep Edge Caching Enabled:** On Cloudflare Workers and AWS Lambda, keep `WIRE_CACHE_TTL_MS="1500"` (or higher, e.g. `"3000"`) so rapid alert bursts share the cached `/v1/status` snapshot.
3. **Stop Polling on Ticks/Bars:** Never call `/v1/status` inside `on_tick()`, `OnBarUpdate()`, or tight `while` loops. Connect `/v1/ws` or `/v1/stream` once and call O(1) `wire.is_trading_safe()` / `WireNT8Bridge.IsTradingSafe` locally.

---

### 2.6 HTTP `502` (Downstream Broker) & WebSocket `1001` (Graceful Restart)

- **HTTP `502` from Cloudflare Worker / AWS Lambda:** WIRE cleared the trade (`200`), and the gate forwarded the alert to your `DOWNSTREAM_EXECUTION_URL`, **which returned a non-2xx error or timed out**. Inspect `downstream_status` and `downstream_body` in the Worker/Lambda JSON response and verify your broker webhook URL, bearer secret, and JSON fields. *(Only if `gate.wire_error_code` equals `502` did the Worker fail to connect to `wire.sovereigngrid.app`.)*
- **WebSocket Close `1001` (`Going Away`):** Indicates a normal server restart or rolling deployment. All official SDKs automatically reconnect using exponential backoff + jitter (`1s` base to `30s` max). If a `RED_LOCKOUT` was already active, local monotonic cooldown timers stay enforced during the brief reconnect.

---

## 3. SSE `15s` Heartbeats & Proxy Buffering (`/v1/stream`)

Server-Sent Events (`GET https://wire.sovereigngrid.app/v1/stream`) provide HTTP/1.1 firewall-friendly streaming with the exact same `v1` event schema as WebSockets (`connection_established`, `state_snapshot`, `macro_event`, `cooldown_cleared`, `auth_revoked`).

To prevent NAT gateways, load balancers, and corporate proxies from silently dropping idle connections, WIRE emits **`event: heartbeat` every `15` seconds** during quiet periods. Official SDKs run a **`45`-second** idle watchdog (`sse_read_timeout=45.0` in Python, `KeepAliveTimeoutSeconds=45` in C#, `heartbeatTimeoutMs=45000` in Node) and reconnect automatically if 45 seconds pass without any frame.

### Live Unbuffered SSE Diagnostic Command

```bash
curl -N --no-buffer -H "Authorization: Bearer wire_live_YOUR_API_KEY" \
  https://wire.sovereigngrid.app/v1/stream
```

Healthy streams print `event: connection_established` and `event: state_snapshot` **immediately** (sub-second), followed by `event: heartbeat` every `15s`:

```text
event: connection_established
data: {"type":"connection_established","transport":"sse","plan":"pro",...}

event: state_snapshot
data: {"type":"state_snapshot","trading_allowed":true,"shield_paused":false}

event: heartbeat
data: {"type":"heartbeat","api_version":"v1","server":"WIRE/3.2.0",...}
```

### Fixing Stalled or Batched SSE Streams (Proxy Buffering)

If `curl -N` hangs silently for 30–60+ seconds or dumps several heartbeats all at once, an intermediary proxy or local scanner is buffering the HTTP response:

- **Intermediate Nginx Reverse Proxy (on your own infra):** Disable buffering, caching, and gzip on the SSE location, and force HTTP/1.1 chunked streaming (WIRE itself already sends `X-Accel-Buffering: no` and `Cache-Control: no-cache, no-transform`):
  ```nginx
  location = /v1/stream {
      proxy_http_version 1.1;
      proxy_set_header Connection "";
      proxy_buffering off;
      proxy_cache off;
      chunked_transfer_encoding on;
      gzip off;
      proxy_read_timeout 60s;
  }
  ```
- **Caddy Proxy:** Set `flush_interval -1` inside `reverse_proxy` and do not enable response compression on `/v1/stream`.
- **Cloudflare / CDN Proxying:** Never proxy trading bot traffic through an orange-cloud CDN cache when hosting your own relay — use direct DNS-only (`wire.sovereigngrid.app` already serves direct unbuffered TLS) or disable response buffering/gzip for `text/event-stream`.
- **HTTP/1.1 vs. HTTP/2 Idle Timeouts:** Some corporate proxies kill long-lived HTTP/2 streams at 60–100s if `15s` heartbeats are held in a buffer. Ensure HTTP/1.1 keep-alive with unbuffered chunked encoding (`proxy_http_version 1.1`).
- **Local Antivirus / Endpoint TLS Inspection:** Disable "HTTPS Scanning" / "Web Shield" stream buffering for `wire.sovereigngrid.app` in Windows Defender / endpoint security tools so `15s` frames arrive in real time.

---

## 4. NinjaTrader 8 `F5` Compilation & `Sim101` Verification Checks

### 4.1 Clean Add-On Import & `F5` Compile Fixes

Always import `WIRE_NinjaTrader8_AddOn.zip` via **Control Center -> Tools -> Import -> NinjaScript Add-On...** rather than mixing archive imports with partial manual copies.

If **`F5`** compilation in **New -> NinjaScript Editor** fails:

1. **Duplicate `.cs` / Namespace Conflicts:** Verify each file exists **once** in its exact folder under `Documents\NinjaTrader 8\bin\Custom\`:
   - `AddOns\WireClient.cs`
   - `AddOns\WireNT8Bridge.cs`
   - `Indicators\WireStatusHUD.cs`
   - `Strategies\WireSampleStrategy.cs`
2. **Stray `WireClient.csproj` Inside `bin\Custom`:** Delete any `.csproj` file copied into `Documents\NinjaTrader 8\bin\Custom\` (`build_nt8_zip.py` excludes `.csproj` intentionally so NT8 compiles the C# 7.3 sources natively with zero NuGet packages).
3. **Re-compile:** Press **`F5`** in NinjaScript Editor and verify `0` errors in the bottom error panel.

### 4.2 `setx WIRE_API_KEY` Requires a Full NT8 Restart

Setting your API key in Windows PowerShell:

```powershell
setx WIRE_API_KEY "wire_live_YOUR_API_KEY"
```

writes a **Windows User environment variable** only for *newly launched* processes:
- You **must completely close NinjaTrader 8** (exit Control Center, not just a chart) and **relaunch NT8** before `WireStatusHUD` or `WireSampleStrategy` sees `WIRE_API_KEY`.
- **Check Property Precedence:** Both scripts check the `WireApiKey` NinjaScript property **first** (whenever it differs from `wire_live_YOUR_API_KEY`), and fall back to `WIRE_API_KEY` second. If you previously typed a test/old key into `WireApiKey` on a chart or strategy, reset it to `wire_live_YOUR_API_KEY` so `WIRE_API_KEY` takes effect.

### 4.3 First-Run Chart Badge & 5 Live HUD States

Attaching `WireStatusHUD` (`Ctrl+I` on a chart) with the default `wire_live_YOUR_API_KEY` placeholder renders **`STATUS: OFFLINE (FailOpen)`** in the top-right corner (`Set WireApiKey or WIRE_API_KEY env var`), proving compilation and rendering work before you activate your live key:

![NinjaTrader 8 MES MAR27 5-minute chart showing the WireStatusHUD top-right first-run verification badge displaying STATUS: OFFLINE (FailOpen) and prompt to set WireApiKey or WIRE_API_KEY env var](../assets/nt8_5_chart_wire_hud_badge.png)

*Figure 4 — First-run `WireStatusHUD` verification badge (`STATUS: OFFLINE (FailOpen)`) rendered cleanly on an `MES MAR27` chart prior to setting a live key.*

Once your live key is set and the chart is in `State.Realtime`, expect one of five HUD states:
- **`STATUS: GREEN | Bias: +0.14`** (`DarkGreen`) — Connected, hydrated, `IsTradingSafe == true`.
- **`STATUS: LOCKOUT (04:45 (285s))`** (`DarkRed`) — Active `RED_LOCKOUT`, `IsTradingSafe == false`.
- **`STATUS: PAUSED (BYPASS ACTIVE)`** (`DarkGoldenrod`) — Soft bypass active, `IsTradingSafe == true`.
- **`STATUS: OFFLINE (FailOpen)`** (`DimGray`) / **`OFFLINE (FailClosed - Blocked)`** (`OrangeRed`) — Disconnected or unconfigured.
- **`STATUS: AUTH ERROR (4001|4003|4009)`** (`DarkRed`) — Fatal auth error or session cap hit.

### 4.4 `Sim101` & `WireNT8Bridge` Verification Checklist

1. **Control Center -> Strategies Tab:** Confirm `WireSampleStrategy` shows `Enabled = True`, `Account = Sim101`, and `Connection = Simulation` on a live chart (`State.Realtime`). *(Remember: `if (State != State.Realtime) return;` intentionally skips Strategy Analyzer historical bars.)*
2. **Control Center -> New -> NinjaScript Output:** Confirm trace lines appear:
   - Healthy: `[WIRE NT8] Bridge acquired (shared WebSocket session).` and `[WIRE STATE] Status=GREEN_CLEAR | Safe=True | Paused=False | Cooldown=0s`
   - Missing key: `[WIRE NT8 WARN] No WIRE API key configured; set WireApiKey property or WIRE_API_KEY env var.`
3. **Shared `WireNT8Bridge.RefCount` (Prevents `4009`):** All `WireStatusHUD` instances and strategies inside one NT8 process increment `WireNT8Bridge.RefCount` and share **1 single WebSocket**. Keep `WireBaseUrl` and `FailClosed` identical across scripts (the *first* `Acquire(...)` creates the shared `WireClient`), and always pair `Acquire` in `State.DataLoaded` with `Release()` in `State.Terminated`.
4. **`FlattenOnShock` Behavior:** `WireSampleStrategy` defaults `FlattenOnShock = true` (flattens open trades on shock via `ExitLong("WIRE_Shock_Exit")` / `ExitShort("WIRE_Shock_Exit")`). Set `FlattenOnShock = false` if you only want to block **new entries** while letting your existing stops and profit targets manage open positions.
5. **`.NET Framework 4.8` TLS 1.2:** `WireClient` executes `ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;` automatically in its static constructor.

---

## 5. Corporate Proxy, Firewall & TLS Issues

| Symptom | Likely Cause | Exact Fix |
| :--- | :--- | :--- |
| **`/health` fails or times out** | Outbound TCP `443` blocked to `wire.sovereigngrid.app` | Allow outbound HTTPS (`443`) to `wire.sovereigngrid.app` (`GET`, `HEAD`, `Upgrade: websocket`). |
| **`GET /v1/status` works (`200`), but `wss://.../v1/ws` fails handshake** | Corporate firewall, DLP, or antivirus proxy strips `Upgrade: websocket` / `Connection: Upgrade` | Switch to **SSE fallback** (`transport="sse"` in Python, `WireTransport.ServerSentEvents` in C#, or `wire_sse_relay.mjs` in Node.js) over standard HTTPS `GET /v1/stream`. |
| **`AuthenticationException` or `Could not create SSL/TLS secure channel` (Windows)** | Legacy Windows `.NET Framework 4.8` Schannel cipher policy or stale Windows Root CA | Ensure `.NET Framework 4.8+` is installed, run Windows Update for Root CAs, and confirm `SchUseStrongCrypto = 1` is not disabled by Group Policy. |
| **Bot runs behind corporate HTTP proxy** | Direct outbound sockets blocked unless routed via proxy | Export `HTTPS_PROXY` / `HTTP_PROXY` (`https://proxy.corp:3128`). Python `httpx` (`REST` + `SSE`) honors `HTTPS_PROXY` automatically; if WebSocket proxy tunneling fails, use `transport="sse"`. |
| **TLS cert "not yet valid" or skewed countdown display** | System clock drift (`> 60s` off UTC) | Enable NTP time sync (`w32tm /resync` on Windows, `chrony`/`systemd-timesyncd` on Linux). *(Note: `WireStateTracker` uses `time.monotonic()` internally so NTP jumps never break active lockouts.)* |

---

## 6. Common Bot Integration Pitfalls (Do vs. Don't)

| Don't Do This | Do This Instead | Why It Matters |
| :--- | :--- | :--- |
| **Poll `GET /v1/status` inside `on_tick()` / `OnBarUpdate()`** | Connect `/v1/ws` or `/v1/stream` once at startup and check O(1) `wire.is_trading_safe()` / `WireNT8Bridge.IsTradingSafe` | Per-tick REST calls trigger `429` (`60`/`180`/`300` RPM) and add network latency to your hot path. |
| **Gate protective stop-losses or exits with `is_trading_safe()`** | Gate **new entries only** (unless intentionally flattening via `FlattenOnShock`) | Gating exits traps open losing positions during a macro shock spike! |
| **Create one `WireClient` per symbol or NT8 chart** | Share **one** `WireClient` per process (or `WireNT8Bridge` in NT8) | Multiple sockets per process immediately burn Standard (`1`), Pro (`3`), or Firm (`5`) slots and hit `4009`. |
| **Exit without calling `close()` / `aclose()` / `Dispose()` / `Release()`** | Always use `with` / `async with` / `finally` / `using` / `State.Terminated` | Unclosed processes leave zombie stream slots occupied, triggering `4009` on restart. |
| **Wrap `run_ws()` / `Start()` in `while True:` ignoring `4003`** | Handle `on_auth_error` / `OnAuthError` and halt cleanly | Tight-looping on `4003` (`auth_revoked` / `pass_expired`) wastes CPU and triggers abuse blocks. |
| **Pass `?api_key=...` in URLs or commit keys to git** | Use `WIRE_API_KEY` env vars / secret vaults + `Authorization: Bearer` or `X-API-Key` headers | Query-string auth returns `401` on REST/SSE and leaks keys in server/proxy/browser logs. |

---

## 7. Frequently Asked Questions (FAQ)

### Q1: What are the subscription tiers, stream caps, REST limits, and prices?

| Tier (`plan`) | Shared Concurrent Streams (WS + SSE) | REST Rate Limit (60s Window) | Whop Monthly | Whop Annual | Direct TRON USDT (TRC-20) *(Annual-Only · 365d)* |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **Standard** | **`1`** | **`60 req/min`** | **`$29/mo`** *(~~`$39`~~)* | **`$290/yr`** | **`$290`** (`365d` only) |
| **Pro** | **`3`** | **`180 req/min`** | **`$69/mo`** *(~~`$89`~~)* | **`$690/yr`** | **`$690`** (`365d` only) |
| **Firm** | **`5`** | **`300 req/min`** | **`$129/mo`** *(~~`$169`~~)* | **`$1,290/yr`** | **`$1,290`** (`365d` only) |

### Q2: What payment methods are supported, and is there a free trial?

- **Whop Recurring:** Monthly (`$29` / `$69` / `$129`) or Annual (`$290` / `$690` / `$1,290`, ~2 months free).
- **Direct TRON (TRC-20) USDT:** **Annual-only (365-day prepaid)** directly on `sovereigngrid.app` checkout (`$290` Standard / `$690` Pro / `$1,290` Firm). There is **no monthly crypto**, **no lifetime plan**, and **no free trial**.

### Q3: Does keeping `sovereigngrid.app/dashboard/wire` open consume a stream slot?

**No — zero (`0`) WS/SSE cap burn.** The **WIRE — Macro Sentiment Shield** Control Card runs strictly over server-side reads inside `sovereigngrid.app` and never opens a browser WebSocket/SSE stream or stores raw `wire_live_...` API keys in browser JavaScript. You keep 100% of your `1`, `3`, or `5` stream slots for live trading bots.

### Q4: Do plan upgrades or annual renewals require restarting bots or rotating keys?

- **Upgrades (`Standard -> Pro -> Firm`) and Pre-Expiry Renewals:** Updating your Whop tier or renewing an active Annual Direct TRON (TRC-20) USDT subscription **before** `expires_at` updates your concurrency cap, REST rate limit, and `expires_at` in place with **zero downtime** — your existing API key stays active and bots keep running uninterrupted.
- **Expired Passes:** If a 365-day TRON TRC-20 USDT pass passes `expires_at` unrenewed, WIRE automatically expires it (`4003` disconnect), and renewing mints a fresh key shown once on checkout/dashboard.

### Q5: What is the difference between Pause Shield (`shield_paused`) and Rotate / Revoke?

| Action | Stream Behavior (`4003`?) | Bot Gate Behavior | When to Use |
| :--- | :--- | :--- | :--- |
| **Pause Shield** (`2h`, `24h`, `Until Resumed`) | **Zero `4003` disconnects.** Bots stay connected continuously. | `shield_paused: true` -> `is_trading_safe()` returns `true` (while connected); Cloud gates forward with `X-WIRE-Shield-Status: PAUSED`. | Temporarily trading through a scheduled macro event or desk test, then clicking **Resume Shield**. |
| **Rotate / Revoke** | **Immediate `4003` disconnect** across all active WS and SSE sessions. | `fail_mode="closed"` blocks immediately; REST returns `403`; any active pause resets to Armed. | Suspected key exposure, lost key, or offboarding a bot/desk. |

*(Safety reminder: under `fail_mode="closed"`, disconnecting from WIRE or hitting `4003` **always blocks new entries**, even if `shield_paused` was `true`.)*

### Q6: Which brokers and webhook platforms does WIRE work with?

WIRE connects to **any HTTP webhook** — **TradingView**, **TrendSpider**, **PineConnector**, **3Commas**, **WunderTrading**, **Zapier**, **Make.com**, **n8n**, **Cloudflare Workers**, **AWS Lambda**, or custom JSON `POST` execution endpoints. You are never restricted to a closed vendor list.

### Q7: Is the `v3.2.0` SDK compatible with `v3.1.0` servers (and vice versa)?

Yes. `v3.2.0` adds explicit `shield_paused` / `paused_until` fields across `/v1/status`, `state_snapshot`, `macro_event`, and `cooldown_cleared`, plus server-side SQLite `lockout_history` filtering on `GET /v1/logs?status=RED_LOCKOUT&limit=10` (returning `id`, `trigger_family`, and `source_domain`). All official `v3.2.0` SDKs (Python, C#, and Node `wire_sse_relay.mjs`) automatically default omitted `shield_paused` / `paused_until` to `false` / `null` and apply client-side `RED_LOCKOUT` filtering when querying `v3.1.0` servers.

### Q8: How do I contact support, and what diagnostics should I include?

Email **`info@sovereigngrid.app`**. **Never paste or attach a raw `wire_live_...` API key** in emails, screenshots, or tickets. Include:
1. Masked **`key_prefix`** (e.g., `wire_live_xxxx...`) or **`key_id`** from `sovereigngrid.app/dashboard/wire`.
2. Output of `GET https://wire.sovereigngrid.app/health`.
3. Exact HTTP status or WebSocket close code (`4001`, `4003`, `4009`, `423`, `429`, `502`).
4. Integration stack (`Python SDK`, `NinjaTrader 8`, `C#`, `Cloudflare Worker`, `AWS Lambda`, `Node SSE`, `n8n`, `Make.com`) and transport (`ws`, `sse`, or `rest`).
5. Exact **UTC timestamp** of the incident and sanitized error log lines.
