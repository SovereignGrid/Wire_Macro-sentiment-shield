![WIRE — Macro Sentiment Shield](../assets/wire-wordmark-light.png)

# WIRE — Macro Sentiment Shield & Circuit-Breaker API: How-To-Use & Dashboard Guide

**Operational Playbook for the `sovereigngrid.app` Control Card, `fail_mode` Engineering, and Multi-Stack Entry Gating**

| Specification | Details |
| :--- | :--- |
| **Product Version** | `v3.2.0` (`API v1` · OpenAPI `3.1.0`) |
| **REST / SSE Base URL** | `https://wire.sovereigngrid.app` |
| **WebSocket URL** | `wss://wire.sovereigngrid.app/v1/ws` |
| **Dashboard Control Card** | `https://sovereigngrid.app/dashboard/wire` |
| **Live Feed Coverage** | `15/15` Active Feeds (`7` Direct Official US Gov + `8` Breaking Macro/FX Wires) |
| **Plan Caps** | **Standard:** `1` WS/SSE stream · `60 req/min` · **Pro:** `3` WS/SSE streams · `180 req/min` · **Firm:** `5` WS/SSE streams · `300 req/min` |
| **Support** | `info@sovereigngrid.app` |
| **Companion Guides** | [Python Quickstart](./PYTHON_QUICKSTART.md) · [NinjaTrader 8 & C# Guide](./NINJATRADER8_CSHARP_GUIDE.md) · [Cloud & No-Code Guide](./CLOUD_NOCODE_GUIDE.md) · [Troubleshooting & FAQ](./TROUBLESHOOTING_AND_FAQ.md) |

---

## 1. How WIRE Protects Automated & Hybrid Desks

**WIRE — Macro Sentiment Shield & Circuit-Breaker API (`v3.2.0`)** acts as an independent external macro risk gate beside your trading engine. Rather than embedding brittle keyword filters or transformer models inside each bot, your strategies query or stream one authoritative gate signal (`GREEN_CLEAR` or `RED_LOCKOUT`) backed by **`15/15` live feeds** (`7` direct official US government sources including Fed, BLS, BEA, and Census plus `8` breaking macro/FX news wires) and CPU-pinned `ProsusAI/finbert` directional sentiment (`directional_bias` in `[-1.0, +1.0]`).

- **Layer 1 Deterministic Shock Gate (`RED_LOCKOUT`):** Scheduled Tier-1 US catalysts (`US_NFP`, `US_CPI`, `US_PCE`, `US_FOMC_DECISION`, `US_TARIFF_SHOCK`, `SYSTEMIC_HALT`) trigger a **`600s` (10-minute)** entry cooldown; Tier-2 US prints (`US_PPI`, `US_GDP`, `US_RETAIL_SALES`, `US_JOLTS`, `US_CLAIMS`) trigger a **`300s` (5-minute)** cooldown. Release-family deduplication and negative commentary/foreign guards prevent false positives.
- **Layer 2 Sentiment Telemetry (`GREEN_SCORED`):** Non-shock macro headlines passing freshness checks emit a normalized FinBERT `directional_bias` float (`-1.0` bearish to `+1.0` bullish) for optional directional filtering.
- **Core Safety Principle:** WIRE gates **new risk-increasing entries only**. Your open-position risk-reducing exits, trailing stops, and broker-native hard stop-losses must remain unblocked at all times.

---

## 2. The WIRE Shield Control Card (`https://sovereigngrid.app/dashboard/wire`)

Your subscriber console on `sovereigngrid.app` hosts the **WIRE — Macro Sentiment Shield** Control Card, giving you live macro visibility, soft-bypass pause control, one-time key rotation, and a persistent lockout audit ledger without touching bot config files or burning stream capacity.

### 2.1 Dark Command-Center Theme & 3-Zone Header Bar

The Control Card follows the **Sovereign Grid Dark Command-Center** visual language so operators can read circuit-breaker status at a glance during fast markets:

| Visual Element | Hex Token | Command-Center Role |
| :--- | :--- | :--- |
| **Canvas Backdrop** | `#0A0A0C` | Deep Obsidian viewport backdrop |
| **Elevated Surfaces** | `#121215` / `#151519` | Primary card shell, Live Pulse tiles, ledger rows, and modal surface |
| **Hairline Borders** | `#24242A` | Crisp `1px` panel outlines, dividers, and badge chips |
| **Sovereign Gold** | `#D4AF37` / `#C9A44C` | Centered tracked title, section headings, active bypass presets |
| **Emerald / Clear** | `#10B981` / `#2DD4BF` | `ARMED`, `GREEN_CLEAR`, `15/15 FEEDS` online dot, positive bias |
| **Crimson / Lockout** | `#EF4444` / `#DC2626` | `LOCKOUT`, `RED_LOCKOUT` banner, countdown timer, **Rotate Key** action |
| **Amber / Bypass** | `#F59E0B` | `PAUSED` soft bypass, stream-cap warning, `< 72h` renew notice |
| **Typography** | `#8A8F98` / `#F4F4F5` | Muted steel labels and crisp off-white `tabular-nums` values |

Across the top of the card sits a **3-zone command header bar**:

1. **Top-Left — Logo & Feed Health Pill:** Displays the circular WIRE mark next to `WIRE ENGINE: 15/15 FEEDS` (emerald dot when all feeds are healthy). If any upstream feed degrades, the pill turns amber (`WIRE ENGINE: <healthy>/<total> FEEDS (DEGRADED)`); if telemetry is temporarily unreachable, it turns crimson (`WIRE ENGINE: TELEMETRY UNAVAILABLE`) while preserving the last known timestamp.
2. **Center — Brand Title:** Sovereign Gold tracked uppercase header **`WIRE — MACRO SENTIMENT SHIELD`** above the subtitle `REAL-TIME MACRO CIRCUIT-BREAKER & SOFT-BYPASS CONSOLE · V3.2.0`.
3. **Top-Right — Dual Clock & Shield State Pill:** Live `tabular-nums` **ET (`EST`/`EDT`) | `UTC`** dual-timezone clock paired with the active Shield state badge: **`ARMED`** (emerald), **`LOCKOUT`** (crimson), **`PAUSED`** (amber), or **`INACTIVE`** (slate/crimson).

### 2.2 Zero-Overhead Security Architecture

The dashboard Control Card is engineered so opening it in a browser **never** consumes trading capacity or exposes credentials:

- **Zero Subscriber Stream Burn (`0 dashboard WS/SSE burn`):** The Control Card never opens a `/v1/ws` WebSocket or `/v1/stream` SSE session on your API key. Telemetry flows strictly over authenticated server-side requests on `sovereigngrid.app`, leaving **100%** of your Standard (`1`), Pro (`3`), or Firm (`5`) concurrent streams free for live bots.
- **Zero Raw API Keys in Browser JavaScript:** WIRE hashes every key with SHA-256 and never stores plaintext keys on disk. `sovereigngrid.app` never transmits or persists raw `wire_live_...` keys in `localStorage`, `sessionStorage`, cookies, Redux state, or URL query strings. Your resting card shows only the masked prefix (`wire_live_xxxx...`) and non-secret `key_id`. The lone exception is the ephemeral one-time copy dialog right after minting or rotating a key, which wipes the key from browser memory as soon as you close it.
- **Zero Hot-Path Bot Impact:** While your browser tab is visible, the card refreshes every `10–15s` from WIRE's in-memory state cache (and refreshes immediately on tab focus), adding zero disk contention to live order-gate traffic.

### 2.3 Live Pulse & Capacity Readout

The **Live Pulse** panel gives real-time visibility into both global macro conditions and your key's capacity and billing status:

- **`GREEN_CLEAR` (`ARMED`):** Emerald badge (`Trading Allowed`), FinBERT Layer-2 `directional_bias` gauge (`-1.0` to `+1.0`, formatted with sign such as `+0.14`), latest headline (`last_headline`), and timestamp.
- **`RED_LOCKOUT` (`LOCKOUT`):** Crimson badge (`New Entries Halted · Circuit Breaker Active`), live 1-second local countdown **`MM:SS (Ns)`** (e.g., `09:47 (587s)`), matched trigger pills (e.g., `UNEMPLOYMENT RATE`, `NONFARM PAYROLLS`), triggering `last_headline`, and FinBERT `directional_bias` (e.g., `-0.78`).
- **`PAUSED` (`PAUSED`):** Amber badge (`Soft Bypass Active · Trading Allowed`), remaining auto-resume timer + localized resume timestamp (or `Until Resumed` when indefinite). If an active macro shock fires while paused, a prominent crimson warning inside the tile alerts you: *"Live wire is in RED_LOCKOUT (`03:45 (225s)` remaining) — bypassed while paused."*
- **`INACTIVE (4003)` (`INACTIVE`):** Displayed if a subscription or prepaid pass has expired or been revoked, showing the exact reason (`revoked_reason`) and a **Renew / Reactivate** button.
- **Active Streams Counter & Capacity Strip:**
  - **Active Streams:** Displays `active_connections / max_ws_connections` (`X / 1` Standard, `X / 3` Pro, `X / 5` Firm) with the live `WS` / `SSE` breakdown and `0 dashboard WS/SSE burn`. When all slots are occupied (`active_connections === max_ws_connections`), the tile turns amber with *"Stream cap reached — additional bots receive `4009`."* and an inline upgrade link (**Upgrade to Pro** or **Upgrade to Firm**).
  - **Plan & REST Cap:** `Standard · 60 req/min`, `Pro · 180 req/min`, or `Firm · 300 req/min`.
  - **Billing & Expiry:** Shows **`Recurring (Whop)`** for Whop monthly/annual subscriptions, or **`Annual TRC-20 USDT · Valid until <localized date/time>`** (with exact UTC hover tooltip) for 365-day prepaid Direct TRON (TRC-20) USDT plans. When fewer than **`72 hours`** remain on an annual TRC-20 pass, an amber **`Renew Soon`** badge appears — renewing before expiry extends your window in place with zero downtime and keeps your existing key active.
  - **Subscriber & Last Bot Activity:** Shows your subscriber label and relative last-seen indicator (e.g., `12s ago`) with full timestamp on hover.

![WIRE Shield Control Card in ARMED GREEN_CLEAR state showing 15/15 feeds, +0.14 directional bias, 2/3 streams, and Last 10 Lockouts](../assets/dashboard_green_clear.png)

*Figure 1 — `sovereigngrid.app` WIRE Shield Control Card in `ARMED` (`GREEN_CLEAR`) state displaying `15/15` feeds, `+0.14` directional bias, `2 / 3` Pro streams (`0 dashboard WS/SSE burn`), masked key prefix `wire_live_xxxx...`, and the Last 10 Lockouts terminal ledger.*

![WIRE Shield Control Card in LOCKOUT RED_LOCKOUT state showing 09:47 (587s) countdown, -0.78 bias, 1/1 Standard stream cap warning, and TRC-20 annual expiry](../assets/dashboard_red_lockout.png)

*Figure 2 — WIRE Shield Control Card during an active `RED_LOCKOUT` (`09:47 (587s)` countdown, `UNEMPLOYMENT RATE` & `NONFARM PAYROLLS` trigger pills, `-0.78` bias), also illustrating the `1 / 1` Standard stream-cap warning and Annual TRC-20 USDT expiry readout.*

### 2.4 Last 10 Lockouts Dark Terminal Ledger

Anchored at the bottom of the card, the **Last 10 Lockouts** table pulls persistent `RED_LOCKOUT` records (newest first) that survive server restarts. When no shocks have fired recently, it renders an active-monitoring empty state (`15/15 live feeds`).

| Column | Source & Formatting Behavior |
| :--- | :--- |
| **`Time (Local)`** | Automatically formatted from `timestamp_utc` into your browser's active IANA timezone (shown in the top-right ledger header); hover to inspect exact `ET` and `UTC` timestamps. |
| **`Trigger Family`** | Monospace crimson badge (`US_CPI`, `US_NFP`, `US_JOLTS`, `US_PCE`, `US_FOMC_DECISION`, `US_TARIFF_SHOCK`, `SYSTEMIC_HALT`) paired with `matched_triggers` sub-labels below. |
| **`Duration`** | Displays human-readable and raw cooldown lengths such as `10m (600s)` or `5m (300s)`. |
| **`Headline`** | Verbatim breaking news or official agency release headline that tripped the circuit breaker. |
| **`Source`** | Clean publisher domain chip (`bls.gov`, `investing.com`, `forexlive.com`, `apps.bea.gov`, `federalreserve.gov`, `marketwatch.com`, `cnbc.com`) — raw RSS XML endpoints are never rendered as clickable links. |

### 2.5 Pause / Resume Soft Bypass (`shield_paused` & `paused_until`)

Discretionary operators and systematic desks sometimes want to trade directly through a scheduled print or test execution pipelines without stopping running bots or editing code.

- **Duration Presets:** In the `ARMED` state, select **`2h`** *(recommended session default)*, **`24h`** *(full trading day)*, or **`Until Resumed`** *(manual re-arm, `paused_until: null`)* and click **Pause Shield**.
- **Zero `4003` Disconnects:** Pausing flips `shield_paused: true` on your key without revoking it. All connected `/v1/ws` and `/v1/stream` bots stay online with **zero `4003` drops** and immediately receive the updated pause state.
- **Effective Gate Behavior:** Connected SDKs continue returning `is_trading_safe() == True` / `IsTradingSafe == true`, while cloud/webhook relays keep forwarding alerts with response header **`X-WIRE-Shield-Status: PAUSED`** (and `X-WIRE-Paused-Until` when timed).
- **Auto-Re-Arm & One-Click Resume:** While paused, you can extend (`+2h` / `Until Resumed`) or click **Resume Shield Now** to re-arm every active session immediately. Timed pauses automatically re-arm when `paused_until` elapses. *(Pause controls are disabled if your key is not `active`.)*

![WIRE Shield Control Card in PAUSED soft-bypass state showing remaining auto-resume timer and live RED_LOCKOUT bypass warning](../assets/dashboard_paused.png)

*Figure 3 — Control Card in `PAUSED` soft-bypass state displaying the remaining auto-resume window (`01:41:59`), the underlying `RED_LOCKOUT` bypass notice, quick-extend options (`+2h` / `Until Resumed`), and **Resume Shield Now**.*

![Split view synchronizing dashboard PAUSED state with Python SDK lockouts_and_pause.py terminal output](../assets/py_4_paused_split_view.png)

*Figure 4 — Live dashboard-to-SDK synchronization: pausing on `sovereigngrid.app` sets `paused=True` (`safe=True`) across connected Python bots with zero `4003` disconnects while `get_lockouts(limit=10)` returns persistent lockout history.*

### 2.6 Atomic One-Time Key Rotation

Because WIRE stores only SHA-256 key hashes, **there is no "Show / Reveal Key" button** on the **API Key & Access** panel — only your masked prefix (`wire_live_xxxx...`) and non-secret `key_id` (`f6e5d4c3b2a1`). If you misplace a key or suspect credential exposure, rotate atomically:

1. **Step 1 — Warning & Confirmation Dialog:** Clicking **Rotate Key** opens a confirmation warning that rotating immediately invalidates `wire_live_xxxx...`, terminates all live sessions on that key with **`4003` (`auth_revoked`)**, preserves your plan limits (`max_ws_connections`, `rate_limit_per_min`) and billing expiry (`expires_at`), and resets any active `shield_paused` bypass back to **`ARMED`**.
2. **Step 2 — One-Time Copy Modal (`Cache-Control: no-store`):** Upon confirming, the response returns with strict `Cache-Control: no-store` headers and renders the new raw key once inside a selectable box alongside **Copy API Key** (`Copied!`) and the exact count of disconnected sessions (e.g., `Disconnected: 2 session(s)`).
3. **Required Acknowledgment & Wipe:** You must check *"I have copied and securely stored this key (it will not be shown again)."* before **DONE — WIPE KEY & CLOSE** clears the secret permanently from browser state and updates the resting prefix.
4. **Prefix-Only Security Alert Email:** WIRE automatically dispatches a **prefix-only** security confirmation email showing only the old and new masked prefixes — raw rotated keys are **never** sent in plaintext email. Update `WIRE_API_KEY` across your bots/relays and restart listeners.

![One-time API key rotation modal showing Cache-Control: no-store copy box, disconnected session count, and required acknowledgment checkbox](../assets/dashboard_rotate_modal.png)

*Figure 5 — Atomic one-time **Rotate Key** modal (`Cache-Control: no-store`, placeholder `wire_live_YOUR_API_KEY`, disconnected session count, and mandatory copy-confirmation checkbox before wiping from browser memory).*

---

## 3. `fail_mode="closed"` vs. `fail_mode="open"` Strategy Guidance

All WIRE client kits (`WireClient` in Python, `WireClient` / `WireNT8Bridge` in C#, and the Cloudflare/Lambda/Node cloud gates) implement the same deterministic state machine. Note that SDK constructors default to **`fail_mode="open"`** (`WireFailMode.Open` / `FailClosed = false` / `WIRE_FAIL_MODE="open"`) unless you explicitly enable **`"closed"`**.

| Condition / Failure Mode | `fail_mode="closed"` (Strict Risk Mode) | `fail_mode="open"` (Non-Blocking Telemetry) |
| :--- | :--- | :--- |
| **Cold Boot (Pre-Hydration)** | **Blocks** new entries until initial `state_snapshot` (or `GET /v1/status`) arrives. | **Allows** new entries while initial hydration completes. |
| **Transient Network Drop** *(while `GREEN_CLEAR`)* | **Blocks** new entries throughout reconnect backoff until re-hydrated. | **Allows** new entries while background reconnect backoff runs. |
| **Active `RED_LOCKOUT` + Disconnect** | **Blocks** new entries using local monotonic timer (or until reconnect). | **Blocks** new entries! Local monotonic timer enforces remaining cooldown even offline. |
| **Key Revoked / Rotated (`4003`)** | **Permanently blocks** new entries and halts reconnect loop (`on_auth_error`). | **Halts** reconnect loop (`on_auth_error`); allows entries unless an unexpired local lockout timer is active. *(Cloud HTTP gates forward with `FAIL_OPEN_BYPASS`.)* |
| **Stream Cap Reached (`4009`)** | Rejects excess listener **without** disrupting live slots; excess process blocks (`423` on cloud/excess bot). | Rejects excess listener **without** disrupting live slots; excess process stays open (`FAIL_OPEN_BYPASS` if cloud). |
| **Subscriber Soft Bypass (`PAUSED`)** | **Allows** entries while connected (`shield_paused=true`); **still blocks** immediately if disconnected or `4003`. | **Allows** entries (`X-WIRE-Shield-Status: PAUSED` on cloud relays) until resumed or `paused_until` expires. |
| **Risk-Reducing Exits / Stop-Losses** | **ALWAYS UNBLOCKED** (by strategy placement before entry gate). | **ALWAYS UNBLOCKED** (by strategy placement before entry gate). |

### Choosing the Right Mode for Your Desk

- **Deploy `fail_mode="closed"` (`WireFailMode.Closed` / `FailClosed = true`) when:**
  - Running **live funded accounts**, **prop firm evaluations or funded accounts** (where one unguarded NFP/CPI spike can breach daily loss limits), or **unattended VPS/cloud bots**.
  - You treat macro protection as a mandatory pre-trade control: if your bot cannot verify wire state (network outage, expired pass, or rotated key), new entries must halt until restored.
- **Deploy `fail_mode="open"` (`WireFailMode.Open` / `FailClosed = false`) when:**
  - Running **paper trading**, **shadow telemetry**, **passive chart HUDs** (`WireStatusHUD` monitoring without automated order blocks), or **discretionary/execution-critical workflows** where an upstream internet hiccup must never block order flow (noting that any *already received* active `RED_LOCKOUT` still enforces its local monotonic cooldown timer).

---

## 4. Core User Code Patterns (All 3 Stacks)

Every integration follows the exact same three-point discipline: **(1)** create/acquire one shared client per process, **(2)** gate **new entries only** with an `O(1)` check (or edge-cached relay rule), and **(3)** release the stream cleanly on shutdown.

### 4.1 Python (`WireClient`)

Install `wire-sdk` (`pip install -e sdk/python`) and export `WIRE_API_KEY="wire_live_YOUR_API_KEY"`. Call `wire.is_trading_safe()` directly inside your hot loop (`O(1)` zero network/disk I/O) and inspect `wire.is_paused` / `wire.paused_until` or `wire.get_lockouts(limit=10)` as needed:

```python
import os
from wire_client import WireClient

wire = WireClient(
    os.environ["WIRE_API_KEY"],
    fail_mode="closed",  # Block entries on cold boot, drop, or 4003
)
try:
    wire.start(transport="ws")
    wire.wait_until_ready(timeout=5.0)
    recent_lockouts = wire.get_lockouts(limit=10)  # Persistent history

    # Inside your on_tick() / on_bar() loop:
    if has_exit_signal:
        submit_order("SELL", position_qty)  # Exits & stops NEVER blocked
    elif has_entry_signal:
        if not wire.is_trading_safe():      # O(1) zero-I/O gate check
            st = wire.get_cached_state()
            rem = st.cooldown_remaining_seconds
            print(f"[BLOCKED] {st.status} ({rem}s)")
        else:
            if wire.is_paused:
                print(f"[PAUSED] until={wire.paused_until or 'manual'}")
            submit_order("BUY", 1)
finally:
    wire.close()  # Clean WS close releases your concurrent stream slot
```

![Side-by-side code diff integrating WireClient into an EMA crossover trading bot](../assets/py_2_bot_diff.png)

*Figure 6 — Minimal three-point Python integration (`WireClient(..., fail_mode="closed")`, `O(1)` `is_trading_safe()` entry gate, and `start()` / `finally: close()`), leaving risk-reducing `SELL` exits unblocked. See [Python Quickstart](./PYTHON_QUICKSTART.md) for `AsyncWireClient`, SSE fallback (`transport="sse"`), and callbacks.*

### 4.2 NinjaTrader 8 (`OnBarUpdate()`)

Import `WIRE_NinjaTrader8_AddOn.zip` via **Tools -> Import -> NinjaScript Add-On...**, set `WIRE_API_KEY` (Windows user env var) or `WireApiKey`, and share **one** process-wide WebSocket across all charts and strategies via `WireNT8Bridge`:

```csharp
protected override void OnStateChange()
{
    if (State == State.SetDefaults) {
        WireBaseUrl = WireClientOptions.DefaultBaseUrl;
        FailClosed = true; FlattenOnShock = false;
    } else if (State == State.DataLoaded) {
        string key = ResolveApiKey(); // WireApiKey or WIRE_API_KEY env
        WireNT8Bridge.Acquire(key, WireBaseUrl,
            FailClosed ? WireFailMode.Closed : WireFailMode.Open);
    } else if (State == State.Terminated)
        WireNT8Bridge.Release();
}

protected override void OnBarUpdate()
{
    if (CurrentBar < 25) return;
    if (Position.MarketPosition == MarketPosition.Long
        && CrossBelow(_fast, _slow, 1)) { ExitLong(); return; }
    if (State == State.Realtime && !WireNT8Bridge.IsTradingSafe) {
        if (FlattenOnShock) {
            if (Position.MarketPosition == MarketPosition.Long)
                ExitLong("WIRE_Shock_Exit");
            if (Position.MarketPosition == MarketPosition.Short)
                ExitShort("WIRE_Shock_Exit");
        }
        return; // Block new entries on RED_LOCKOUT / FailClosed outage
    }
    if (Position.MarketPosition != MarketPosition.Flat) return;
    if (CrossAbove(_fast, _slow, 1)) EnterLong(1, "EmaLong");
    else if (CrossBelow(_fast, _slow, 1)) EnterShort(1, "EmaShort");
}
```

Check `WireNT8Bridge.ShieldPaused` and `WireNT8Bridge.PausedUntil` when logging soft-bypass state, and invoke `WireNT8Bridge.GetLockoutsAsync(10)` inside `Task.Run(...)` so REST calls never block the NinjaTrader 8 bar thread.

![NinjaTrader 8 MES MAR27 chart showing the WireStatusHUD top-right verification badge](../assets/nt8_5_chart_wire_hud_badge.png)

*Figure 7 — NinjaTrader 8 `MES MAR27` chart displaying `WireStatusHUD` in the top-right corner during first-run verification (`STATUS: OFFLINE (FailOpen)` before replacing `wire_live_YOUR_API_KEY`). See [NinjaTrader 8 & C# Guide](./NINJATRADER8_CSHARP_GUIDE.md) for all 5 live HUD states and standalone `.NET` recipes.*

### 4.3 Universal Cloud & HTTP Webhook Gate

WIRE's HTTP gate architecture is completely **payload-agnostic**: your relay intercepts any incoming JSON alert webhook, verifies WIRE status once (`GET /v1/status` with optional `1500ms` TTL caching), and forwards the original payload verbatim to any downstream bot or broker endpoint.

```text
Any Incoming Alert Webhook (TradingView, TrendSpider, Zapier, Custom POST)
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ WIRE HTTP Gate (Cloudflare Worker / AWS Lambda / n8n / Make / Relay)    │
│                                                                         │
│ 1. GET https://wire.sovereigngrid.app/v1/status  (Header-Only Auth)     │
│ 2. Evaluate: trading_allowed === true || shield_paused === true         │
└──────────────────┬───────────────────────────────────┬──────────────────┘
                   │ Allowed / Paused                  │ Locked (Armed)
                   ▼                                   ▼
   200 OK -> Forward to Any Bot/Broker     423 Locked (blocked_by_wire)
   (X-WIRE-Shield-Status: ACTIVE|PAUSED)   (X-WIRE-Shield-Status: ACTIVE)
```

Illustrative platforms that plug directly into this universal gate pattern include **TradingView**, **TrendSpider**, **PineConnector**, **3Commas**, **WunderTrading**, **Zapier**, **Make.com**, **n8n**, **Cloudflare Workers**, **AWS Lambda**, and **custom JSON `POST` webhooks** *(illustrative examples only — any HTTP tool capable of sending or receiving `POST` webhooks works identically)*:

```js
// Universal payload-agnostic HTTP gate (Workers, Lambda, Node, or relay)
const res = await fetch("https://wire.sovereigngrid.app/v1/status", {
  headers: { Authorization: `Bearer ${env.WIRE_API_KEY}` }, // Or X-API-Key
});
if (!res.ok) {
  return failMode === "closed"
    ? jsonResponse(423, { action: "blocked_by_wire", code: "FAIL_CLOSED" })
    : forwardWebhook(incomingPayload, "FAIL_OPEN_BYPASS");
}
const wire = await res.json();
const allow = wire.trading_allowed === true || wire.shield_paused === true;
if (!allow) {
  return jsonResponse(423, {
    action: "blocked_by_wire",
    status: wire.status,
    cooldown_remaining_seconds: wire.cooldown_remaining_seconds,
  });
}
const shieldHeader = wire.shield_paused === true ? "PAUSED" : "ACTIVE";
return forwardWebhook(incomingPayload, shieldHeader); // HTTP 200 OK
```

![Cloudflare Worker POST /webhook verification showing HTTP 200 OK on GREEN_CLEAR versus HTTP 423 Locked on RED_LOCKOUT and soft-bypass PAUSED proof](../assets/cloud_3_webhook_200_vs_423.png)

*Figure 8 — Side-by-side `POST /webhook` verification of `cloudflare_worker_relay.js`: `GREEN_CLEAR` forwards (`HTTP/1.1 200 OK`, `X-WIRE-Shield-Status: ACTIVE`), `RED_LOCKOUT` blocks (`HTTP/1.1 423 Locked`, `action: "blocked_by_wire"`), and soft bypass forwards with `X-WIRE-Shield-Status: PAUSED`. See [Cloud & No-Code Guide](./CLOUD_NOCODE_GUIDE.md) for drop-in Cloudflare, Lambda, Node SSE, n8n, and Make.com templates.*

---

## 5. Daily Pre-Session & Operational Checklist

Run this 60-second check before opening your trading session:

- [ ] **Verify `15/15` Engine Health & Shield Mode:** Open `https://sovereigngrid.app/dashboard/wire` (or query `GET https://wire.sovereigngrid.app/health`) and confirm **`WIRE ENGINE: 15/15 FEEDS`** is green. Confirm the top-right badge shows **`ARMED`** (not accidentally left **`PAUSED`** from a prior session).
- [ ] **Verify Header-Only Auth:** Ensure every REST, SSE, and WebSocket client sends `Authorization: Bearer wire_live_YOUR_API_KEY` or `X-API-Key: wire_live_YOUR_API_KEY` in HTTP headers (never `?api_key=...` query strings, which return `HTTP 401`).
- [ ] **Audit Stream Slot Discipline:** Confirm active bots share one stream per process (`WireClient` / `WireNT8Bridge.Acquire`) and check that your dashboard **Active Streams** counter stays within your plan cap (**Standard:** `1`, **Pro:** `3`, **Firm:** `5`) to prevent `4009` rejections. For cloud webhook relays, keep `WIRE_CACHE_TTL_MS` at `1500` or higher so alert bursts stay cleanly inside REST rate limits.
- [ ] **Confirm Entry-Only Gating & `fail_mode`:** Verify your strategy gates **new entries only** while leaving risk-reducing exits and broker-side hard stop-losses unconditional, and confirm live funded accounts use `fail_mode="closed"` (`WireFailMode.Closed` / `FailClosed = true`).
- [ ] **Check Secret Storage & Pass Expiry:** Keep keys exclusively in environment variables (`WIRE_API_KEY`), Wrangler/AWS Secrets Manager, or encrypted n8n/Make credentials — never in git commits or plaintext logs. On Annual Direct TRON (TRC-20) USDT plans, renew ahead of expiry whenever the `< 72h` amber **`Renew Soon`** badge appears.

---

## 6. Institutional Trading-API Risk & Best-Effort Telemetry Disclaimer

1. **Informational Circuit-Breaker Signal Only — Not Financial Advice:** **WIRE — Macro Sentiment Shield & Circuit-Breaker API** provides automated macroeconomic headline classification, deterministic event lockout timers, and FinBERT sentiment telemetry strictly as an informational and technical risk-workflow tool. Nothing produced by the WIRE API, its SDKs, the `sovereigngrid.app` Control Card, or this guide constitutes investment advice, trading advice, financial advice, or a solicitation or recommendation to buy, sell, hold, or flatten any financial instrument, futures contract, currency, security, or digital asset.
2. **Best-Effort External Telemetry:** WIRE ingests macroeconomic disclosures from third-party news aggregators and official government RSS publishers over the public internet. Upstream publisher embargoes, CDN propagation delays, DNS resolution issues, upstream rate limits, headline phrasing anomalies, or network outages may delay, omit, or alter event delivery. Accordingly, WIRE is provided on an **"as-is" and "best-effort"** telemetry basis without any warranty of uninterrupted uptime, sub-second global propagation, or 100% capture of all market-moving events.
3. **Subscriber Ownership of Execution & Risk Controls:** Automated trading involves substantial risk of loss and is not suitable for every market participant. The subscriber retains sole and exclusive responsibility for order routing, broker connectivity, position sizing, leverage, margin compliance, broker-native hard stop-loss orders, and the configuration of client-side `fail_mode` (`"closed"` vs. `"open"`), exit-order routing, and `shield_paused` soft-bypass overrides. WIRE never has access to subscriber brokerage accounts and never executes, modifies, or cancels broker orders on a subscriber's behalf.
4. **No Guarantee of Trading Outcomes:** Operational metrics, benchmark measurements, and historical lockout logs reflect observed telemetry and do not represent a guarantee of future system availability, macro detection recall, or trading profitability.

---

*WIRE — Macro Sentiment Shield & Circuit-Breaker API (`v3.2.0`) · Support: `info@sovereigngrid.app`*
