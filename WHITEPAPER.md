![WIRE — Macro Sentiment Shield](assets/wire-wordmark-light.png)

# WIRE — Macro Sentiment Shield & Circuit-Breaker API

**Technical Architecture, Audited 8-Day Soak Telemetry & Multi-Platform Integration Reference**

| Document Field | Specification |
| :--- | :--- |
| **Product** | WIRE — Macro Sentiment Shield & Circuit-Breaker API |
| **Release Version** | `v3.2.0` (`API v1` · OpenAPI `3.1.0`) |
| **Production Endpoint** | `https://wire.sovereigngrid.app` · `wss://wire.sovereigngrid.app` |
| **Live Feed Coverage** | `15/15` Active Feeds (`7` Direct Official US Gov + `8` Breaking Macro/FX Wires) |
| **Audited Soak Window** | `183.90h` Continuous Live Run (`0` Crashes · `0` Engine Errors · `0` False Positives) |
| **Audience** | Quantitative Traders, Algorithmic Bot Engineers, Prop Desks & Execution Architects |

## 1. Executive Summary & The Macro-Shock Problem

### 1.1 Why Algorithmic Trading Systems Fail Around Macro Shocks

Modern algorithmic trading strategies—across index futures (`ES`, `NQ`, `MES`, `MNQ`), FX majors, rates, equities, and digital assets—rely on statistical structure, order-book continuity, and predictable volatility regimes. Those assumptions break down instantaneously during scheduled macroeconomic releases and unscheduled policy shocks:

- **Scheduled Tier-1 US Releases:** Nonfarm Payrolls (NFP) and Unemployment Rate, Consumer Price Index (CPI), Core Personal Consumption Expenditures (PCE), Federal Open Market Committee (FOMC) rate decisions, Producer Price Index (PPI), Gross Domestic Product (GDP), Advance Retail Sales, and JOLTS Job Openings.
- **Unscheduled Policy & Systemic Shocks:** Surprise US tariff announcements or sudden tariff pauses, emergency central bank interventions, geopolitical energy choke-point escalations, and systemic exchange or settlement halts.

During the first seconds following a headline print, liquidity providers pull resting quotes, bid-ask spreads widen sharply, and price whipsaws violently in both directions. Without an external circuit-breaker, automated strategies keep firing new entries directly into thin liquidity—triggering cascading stop-outs, adverse fill slippage, and drawdown breaches.

### 1.2 WIRE's Purpose: A Dedicated External Circuit-Breaker Signal

**WIRE — Macro Sentiment Shield & Circuit-Breaker API (`v3.2.0`)** operates as an independent, always-on macro risk gate that sits beside—not inside—your execution logic. Rather than forcing every trading bot to scrape news feeds, maintain brittle keyword lists, or run heavy NLP models on a trading terminal, WIRE exposes a single authoritative gate state (`GREEN_CLEAR` or `RED_LOCKOUT`) alongside normalized FinBERT directional sentiment (`directional_bias` in `[-1.0, +1.0]`) over WebSockets, Server-Sent Events (SSE), and REST.

> **Core Safety Principle:** WIRE is engineered to **block new risk-increasing entries** during macro shocks while allowing **risk-reducing exits and broker-side stop-losses** to execute without interruption.

### 1.3 Headline Production Metrics at a Glance

| Reliability Pillar | Audited Result | Architecture Significance |
| :--- | :--- | :--- |
| **Continuous Soak Duration** | **`183.90 hours`** (`7d 15h 54m`) | Full Sunday-to-Sunday trading week validated live |
| **Crash Restarts & Engine Errors** | **`0` crashes · `0` engine errors** | Zero unhandled exceptions, zero ASGI `500` responses, zero tracebacks |
| **Lockout Precision (False Positives)** | **`0` false positives** (`833` live headlines) | `100.0%` precision; foreign prints & commentary cleanly excluded |
| **Peak Memory Footprint** | **`436.55 MB`** (`29.10%` of `1,500 MB` cap) | `1,063.45 MB` headroom with `ProsusAI/finbert` resident in RAM |
| **Conditional-GET & Parse Efficiency** | **`99.46%` HTTP `304`** · **`99.70%` XML skip** | Near-zero wasted bandwidth and CPU across `2.56M+` HTTP polls |
| **Local API Gate Latency** | **`0.900 ms` p50 · `1.300 ms` p99** | Sub-millisecond hot-path state reads from in-memory cache |
| **`v3.2.0` Active Feed Coverage** | **`15/15` feeds** (Dual Isolated Loops) | Direct US Gov BLS/BEA/Census/Fed fast-poll lane + 8 macro wires |

---

## 2. Audited 8-Day Production Soak & `v3.2.0` Feed Architecture

### 2.1 Master 8-Day Soak Telemetry Scorecard

Prior to freezing `v3.2.0`, the WIRE core engine completed a continuous **`183.90-hour`** live production soak (`2026-12-05T11:05:49Z` through `2026-12-13T03:00:01Z`), monitored through daily automated telemetry snapshots, structured event logs, and Linux `systemd` cgroup accounting.

| Audited Metric | Production Soak Result | Target / Ceiling | Verdict |
| :--- | :--- | :--- | :---: |
| **Total Wall-Clock Soak Span** | `183.90h` (`168.00h` strict Sun–Sun rolling window) | `>= 168.0h` | **PASS** |
| **Application Crash Restarts (`NRestarts`)** | **`0`** (`0` exceptions, `0` ASGI `500`s, `0` tracebacks) | `0` | **PASS** |
| **Resident Memory Range (`MemoryCurrent`)** | `358.59 MB` (Day 0) to `435.71 MB` (Day 7) | `< 1,500 MB` | **PASS** |
| **Peak Memory (`MemoryPeak`)** | **`436.55 MB`** (`29.10%` of cap; logarithmic plateau) | `<= 1,500 MB` | **PASS** |
| **Average CPU Utilization** | `0.54%` single-core avg (`0.22%` of `250%` cgroup quota) | `< 25%` | **PASS** |
| **Total Captured HTTP Feed Polls** | **`2,561,327`** polls across continuous monitoring | Continuous | **PASS** |
| **HTTP `304 Not Modified` Ratio (CG Feeds)** | **`99.46%`** (`1,918,561 / 1,929,041` conditional-GET polls) | `> 95%` | **PASS** |
| **Aggregate XML Parse Skip Efficiency** | **`99.70%`** (`2,553,617 / 2,561,327` skipped via `304` + SHA-256) | `> 98%` | **PASS** |
| **Aggregate Non-`200/304` Error Ratio** | **`0.0387%`** (`991 / 2,561,327`; every feed `< 0.08%`) | `< 1.0%` | **PASS** |
| **ForexLive `20.0s` HTTP `429` Backoffs** | **`0`** HTTP `429`s · **`0`** backoffs across `31,773` polls | `0` | **PASS** |
| **Live Headlines Processed** | **`833`** (`831` `GREEN_SCORED` + `2` `RED_LOCKOUT`) | Full audit | **PASS** |
| **`RED_LOCKOUT` False Positives** | **`0`** (`100.0%` precision across all `833` live headlines) | `0` | **PASS** |
| **Direct Official FOMC Catch Latency** | **`8 seconds`** (`2026-12-09T19:00:08Z` via `federalreserve.gov`) | `< 15s` | **PASS** |

**What the Soak Proved—and What `v3.2.0` Hardened:** Operational stability achieved an **A+** rating across all 8 days (`0` crashes, `0` false positives, `0` ForexLive rate-limit hits, flat memory plateau). Crucially, forensic comparison of live releases revealed a structural contrast: direct official Federal Reserve polling caught the December 9 FOMC decision in **`8 seconds`**, whereas third-party RSS aggregators lagged scheduled `08:30 EST` US inflation and labor prints by **`4 to 16 minutes`**. Release `v3.2.0` closes that propagation gap directly at the source.

### 2.2 `v3.2.0` `15/15` Dual-Loop Feed Architecture

WIRE `v3.2.0` expands live coverage to **`15/15` healthy feeds** organized into **two strictly isolated asynchronous polling loops**, ensuring slow or rate-limited third-party media wires can never head-of-line block primary US government releases.

| Polling Lane | Source Agency / Wire | Feeds | Lockout Coverage & Engineering Role | Poll Efficiency Mechanism |
| :--- | :--- | :---: | :--- | :--- |
| **Lane 1: Direct Official US Gov Fast-Poll** | Federal Reserve (`federalreserve.gov`) | `1` | FOMC Monetary Policy Decisions (`600s` lockout; `YYYY-MM-DD` date disambiguation) | HTTP `304` (`ETag` + `Last-Modified`) |
| **Lane 1: Direct Official US Gov Fast-Poll** | Bureau of Labor Statistics (`bls.gov`) | `4` | Dedicated US CPI (`600s`), NFP / Employment (`600s`), PPI (`300s`), JOLTS (`300s`) with embargo-aware pre-release age window | HTTP `304` (`ETag` + `Last-Modified`, `~14 ms`) |
| **Lane 1: Direct Official US Gov Fast-Poll** | Bureau of Economic Analysis (`apps.bea.gov`) | `1` | National Core PCE / Personal Income & Outlays (`600s`) and GDP Estimates (`300s`); regional State/County/Industry prints strictly excluded | HTTP `304` (`ETag` + `Last-Modified`) |
| **Lane 1: Direct Official US Gov Fast-Poll** | US Census Bureau (`census.gov`) | `1` | Advance Monthly Retail Sales (`300s`; `YYYY-MM-DD` date disambiguation) | HTTP `304` (`Last-Modified`) |
| **Lane 2: Breaking Macro & FX Wires** | Dow Jones / MarketWatch Bulletins | `1` | Ultra-low-latency breaking news wire (`~2.9 ms` rolling EMA, `0.0076%` error rate) | HTTP `304` (`ETag`) |
| **Lane 2: Breaking Macro & FX Wires** | Investing.com (Economy, FX, Markets, Indicators) | `4` | Broad macro, FX, geopolitical, and scheduled US indicator headlines (`~16 ms` EMA) | HTTP `304` (`ETag` + `Last-Modified`) |
| **Lane 2: Breaking Macro & FX Wires** | ForexLive Real-Time Macro Wire | `1` | High-signal FX & macro flash wire locked at `20.0s` cadence (`0` HTTP `429`s in soak) | HTTP `304` (`ETag`) + adaptive backoff |
| **Lane 2: Breaking Macro & FX Wires** | CNBC Finance & Economy | `2` | Secondary US policy/tariff confirmation tuned to `10.0s` cadence (`80%` fewer pulls) | Raw-body **SHA-256 hash skip** (`>99.9%` skip) |

**Three-Layer Stale & CDN-Rollback Defense (`v3.2.0`):** Third-party RSS CDNs occasionally serve stale cached batches during edge failovers. Before any non-official headline enters Layer 2 sentiment scoring, WIRE enforces three independent freshness guards: (1) a strict `2-hour` publication-age cutoff, (2) out-of-range past-year headline filtering, and (3) a per-feed high-water publication timestamp guard that drops articles jumping more than `6 hours` backward behind the feed's observed watermark. Startup deduplication also hydrates both active and recently rotated event logs so restarts never replay prior headlines.

![Audited Local Loopback API Gate Latency Percentiles and Upstream Feed Conditional-GET Polling Efficiency](assets/wire-latency-efficiency-light.png)
*Figure 1: Audited local loopback API gate latency benchmarks (`p50 = 0.900 ms`, `p95 = 1.167 ms`, `p99 = 1.300 ms` across 25 fresh TCP probes) alongside per-feed upstream EMA latency and conditional-GET `304` / SHA-256 XML parse-skip efficiency.*

---

## 3. Two-Layer Detection Engine & Low-Latency Delivery

### 3.1 End-to-End Processing Pipeline

WIRE separates **deterministic shock detection** from **neural sentiment scoring**, ensuring that critical `RED_LOCKOUT` circuit-breaker events never wait behind transformer inference or synchronous disk writes.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│  1. DUAL-LOOP CONDITIONAL INGESTION (15/15 LIVE FEEDS)                       │
│     • Fast-Poll Official US Gov Lane (7 feeds: Fed, BLS x4, BEA, Census)     │
│     • Isolated Macro Aggregator Lane (8 feeds: MarketWatch, Investing, FL,   │
│       CNBC) · HTTP 304 Conditional-GET + SHA-256 Body-Hash Skip (99.70%)     │
└──────────────────────────────────────┬───────────────────────────────────────┘
                                       ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  2. LAYER-1-FIRST BATCH PRE-SCAN (DETERMINISTIC CIRCUIT-BREAKER GATE)        │
│     • US-attributed trigger families (NFP, CPI, PCE, FOMC, Tariffs, Halts)   │
│     • Strict foreign/commentary/historical negative guards (0 FP audited)    │
│     • Immediate RED_LOCKOUT (300s / 600s) — bypasses Layer-2 inference queue │
└──────────────────┬───────────────────────────────────────┬───────────────────┘
                   │ RED_LOCKOUT (Priority Path)           │ Non-Shock Headline
                   ▼                                       ▼
┌─────────────────────────────────────────┐ ┌──────────────────────────────────┐
│  3A. ZERO-JITTER IN-MEMORY FAN-OUT      │ │  3B. LAYER-2 FINBERT SCORING     │
│      • Atomic in-memory state update    │ │      • ProsusAI/finbert (CPU)    │
│      • Pre-serialized JSON broadcast    │ │      • Pinned to 2 Torch threads │
│        to /v1/ws & /v1/stream FIRST     │ │      • Emits directional_bias    │
│      • SQLite WAL + log write AFTER     │ │        in [-1.0, +1.0]           │
└──────────────────┬──────────────────────┘ └──────────────┬───────────────────┘
                   └───────────────────┬───────────────────┘
                                       ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  4. TLS EDGE PROXY (wire.sovereigngrid.app) & MULTI-TRANSPORT DELIVERY       │
│     • Loopback-isolated backend · Header-only auth · SHA-256 hashed keys     │
│     • /v1/ws (WS) · /v1/stream (SSE) · /v1/status · /v1/logs · /health       │
│     • Server-authoritative cooldown_cleared on expiry · Soft-bypass PAUSED   │
└──────────────────────────────────────────────────────────────────────────────┘
```

<!-- pagebreak -->

### 3.2 Layer 1 (Deterministic Trigger Engine) vs. Layer 2 (CPU-Pinned FinBERT)

- **Layer 1 — Deterministic Macro Shock Gate (`RED_LOCKOUT`):**
  - Every newly fetched headline batch is scanned through Layer 1 **first**. If any item matches a high-impact shock rule, WIRE transitions immediately to `RED_LOCKOUT` (`trading_allowed: false`, `shock_alert: true`) without queuing behind Layer 2 inference.
  - **Tiered Lockout Durations:** High-impact Tier-1 catalysts (`US_NFP`, `US_CPI`, `US_PCE`, `US_FOMC_DECISION`, `US_TARIFF_SHOCK`, `SYSTEMIC_HALT`) trigger a **`600-second` (10-minute)** cooldown. Tier-2 scheduled US prints (`US_PPI`, `US_GDP`, `US_RETAIL_SALES`, `US_JOLTS`, `US_CLAIMS`) trigger a **`300-second` (5-minute)** cooldown.
  - **Zero-False-Positive Guardrails:** Release-family deduplication suppresses duplicate lockouts when multiple wires echo the same print, while explicit attribution boundaries exclude foreign central bank actions, foreign inflation/GDP prints, opinion commentary, and retrospective historical articles.
- **Layer 2 — CPU-Pinned FinBERT Sentiment (`GREEN_SCORED`):**
  - Non-shock headlines passing freshness validation are scored by `ProsusAI/finbert` running in PyTorch CPU evaluation mode, pinned to **`2` compute threads** (`1` interop thread) under strict `systemd` resource isolation (`1,500 MB` RAM cap, `250%` CPU quota).
  - Each scored headline emits a normalized `directional_bias` float (`-1.0` strongly bearish to `+1.0` strongly bullish) that strategies can optionally use as a secondary directional filter or regime telemetry metric.

### 3.3 Zero-Jitter Dispatch, SQLite WAL & Zero-Disk-I/O Hot Reads

- **Broadcast Before Disk Persistence:** When a shock triggers, WIRE updates its in-memory state store, pre-serializes the outbound JSON frame once, and fans it out across all active `/v1/ws` and `/v1/stream` connections via pre-encoded text frames **before** committing to SQLite WAL and rotating log storage.
- **Zero-Disk-I/O Read Path:** Subscriber `GET /v1/status` checks, SHA-256 API key validation, initial `state_snapshot` hydration frames, and live ring-buffer reads are served strictly from in-memory data structures—producing **`0.900 ms` p50 / `1.300 ms` p99** local gate latency with zero SQLite lock contention.
- **Persistent `lockout_history` in SQLite WAL:** SQLite operates in Write-Ahead Logging (`WAL`) mode with automated checkpointing (`wal_autocheckpoint=250`) and graceful shutdown truncation. Querying `GET /v1/logs?status=RED_LOCKOUT&limit=10` reads persistent `lockout_history` rows that survive service restarts.
- **Server-Authoritative `cooldown_cleared` Expiry:** A lightweight expiry watcher activates strictly during an active lockout (`0` idle overhead during `GREEN_CLEAR`) and broadcasts `cooldown_cleared` (`reason: "cooldown_expired"`, `cleared_by: "system"`) at exact cooldown expiration so distributed bots and cloud relays re-arm in lockstep without local clock-drift assumptions.

<!-- pagebreak -->

## 4. Public API Surface, Security Model & Shield Control

### 4.1 Production Endpoints (`API v1` · OpenAPI `3.1.0`)

All public subscriber traffic terminates over TLS at `https://wire.sovereigngrid.app` (and `wss://wire.sovereigngrid.app`), fronted by a strict path-allowlisting reverse proxy with the application daemon locked exclusively to loopback.

| Endpoint | Method / Protocol | Authentication | Purpose & Wire Behavior |
| :--- | :--- | :--- | :--- |
| `/health` | `GET`, `HEAD` | Public (None) | Uptime & readiness probe (`HTTP 200` `online` with aggregate `15/15` feed health; `HTTP 503` `degraded` post-warmup if polling stalls or `0` feeds are healthy). |
| `/v1/ws` | `GET` (WebSocket) | Header (`Authorization: Bearer` or `X-API-Key`) | Lowest-latency bidirectional push stream. Emits immediate `connection_established` + `state_snapshot`, live `macro_event` & `cooldown_cleared`, and responds to client `"ping"` with `"pong"`. |
| `/v1/stream` | `GET` (SSE) | Header Only (`Bearer` or `X-API-Key`) | Persistent `text/event-stream` push feed for HTTP-native runtimes. Emits `connection_established`, `state_snapshot`, live events, and `15s` `heartbeat` frames (recommended `45s` client idle watchdog). |
| `/v1/status` | `GET` (REST) | Header Only (`Bearer` or `X-API-Key`) | Point-in-time authoritative gate snapshot (`trading_allowed`, `status`, `cooldown_remaining_seconds`, `directional_bias`, `matched_triggers`, `shield_paused`, `paused_until`). |
| `/v1/logs` | `GET` (REST) | Header Only (`Bearer` or `X-API-Key`) | Structured event ledger (`limit=1..500`). Supports `?status=RED_LOCKOUT` (persistent SQLite `lockout_history`) and `?status=GREEN_SCORED` (in-memory ring buffer). |

### 4.2 Authentication, Capacity Tiers & Deterministic Error Codes

- **Header-Only Credentials & Hash-Only Key Storage:** REST and SSE routes reject query-string keys (`?api_key=...`) with `HTTP 401` to prevent secret leakage into proxy or browser logs. WIRE never stores raw `wire_live_...` keys on disk; keys are hashed with SHA-256 and verified in constant time in memory.
- **Shared Concurrent Stream Pools & Sliding-Window REST Limits:** WebSocket (`/v1/ws`) and SSE (`/v1/stream`) connections share a single per-key concurrency pool across active bot processes, paired with a 60-second sliding-window REST rate limiter (`X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `Retry-After` headers):

| Access Tier | Shared Concurrent Streams (`/v1/ws` + `/v1/stream`) | REST Rate Limit (60s Sliding Window) |
| :--- | :---: | :---: |
| **Standard** | `1` concurrent active stream | `60` requests / minute |
| **Pro** | `3` concurrent active streams | `180` requests / minute |
| **Firm** | `5` concurrent active streams | `300` requests / minute |

| Code (HTTP / WS) | Event / Header Signal | Meaning & Required Client Action |
| :--- | :--- | :--- |
| **`401` / WS `4001`** | `auth_error` | Missing, malformed, or invalid API key (or disallowed query-string key on REST/SSE). Fix credentials before retrying. |
| **`403` / WS `4003`** | `auth_revoked` | API key revoked, rotated, or expired. Server immediately terminates active sessions; **clients must halt reconnect loops immediately**. |
| **`429` / WS `4009`** | `connection_limit_exceeded` · `X-WIRE-Error-Code: 4009` | Shared WS+SSE concurrent session cap reached. Close redundant listeners or share one client bridge per host. |
| **`429` (REST)** | `Retry-After: <seconds>` | Sliding-window REST quota exceeded. Back off for at least `Retry-After` seconds or switch to push streaming (`/v1/ws` or `/v1/stream`). |
| **WS `1001`** | *(graceful close)* | Planned server recycle. Reconnect cleanly with exponential backoff plus jitter and re-hydrate via `state_snapshot`. |

### 4.3 Subscriber Shield Control (`shield_paused`, `paused_until` & `lockout_history`)

Discretionary traders and systematic desks occasionally elect to trade directly through a scheduled release or temporarily bypass lockouts during strategy testing. WIRE `v3.2.0` provides **per-key Soft-Bypass Shield Control** from the `sovereigngrid.app` subscriber console without ever revoking API keys or severing bot connections:

- **Zero `4003` Disconnects on Pause:** Pausing sets `shield_paused: true` and an optional UTC expiry timestamp `paused_until` (using `2h`, `24h`, or `Until Resumed` controls). Active `/v1/ws` and `/v1/stream` sessions remain online and immediately receive updated state.
- **Universal Effective Gate Rule:** All `v3.2.0` SDKs and cloud relays evaluate:
  ```text
  allow_new_entry = (trading_allowed == true) OR (shield_paused == true)
  ```
  When a lockout is active on the global wire while paused, cloud webhook gates still forward orders and emit `X-WIRE-Shield-Status: PAUSED` for complete execution-log traceability.
- **Automatic Re-Arm & Persistent Audit Ledger:** Once `paused_until` elapses—or the operator clicks **Resume Shield**— enforcement re-arms automatically across all connected clients. Meanwhile, persistent `lockout_history` retains recent `RED_LOCKOUT` triggers (`timestamp_utc`, `timestamp_ny`, `trigger_family`, `matched_triggers`, `cooldown_seconds`, `headline`, `source_domain`) for post-session execution review.

---

## 5. Multi-Platform Client Integration Overview

WIRE ships official, production-tested client kits for Python, C# / NinjaTrader 8, and serverless/no-code cloud relays—all adhering to the identical `v3.2.0` wire protocol (`connection_established` -> `state_snapshot` -> live events -> `shield_paused` soft bypass -> clean `4003` halt).

### 5.1 Python SDK (`WireClient` & `AsyncWireClient`)

The Python SDK (`wire-sdk v3.2.0`) runs a single background WebSocket or SSE listener thread and exposes an **`O(1)` zero-I/O hot-path check** (`wire.is_trading_safe()`) directly inside your strategy loop:

- **Three Minimal Integration Points:** (1) instantiate one thread-safe `WireClient(api_key=..., fail_mode="closed")`, (2) guard new entry orders with `if not self.wire.is_trading_safe(): return False` while keeping risk-reducing exits unblocked, and (3) wrap lifecycle in `start()` / `wait_until_ready()` and `finally: close()` so the stream slot releases cleanly.
- **Resilience Built In:** Automatic exponential backoff with jitter, local monotonic cooldown expiry fallback, immediate `4003` reconnect-loop halt via `on_auth_error`, soft-bypass inspection (`wire.is_paused`, `wire.paused_until`), and `wire.get_lockouts(limit=10)` for persistent `RED_LOCKOUT` history retrieval.

![Side-by-side code diff integrating WireClient into an EMA crossover trading bot](assets/py_2_bot_diff.png)
*Figure 2: Minimal three-point `WireClient` integration into a Python trading bot (`fail_mode="closed"`, `O(1)` `is_trading_safe()` entry gate, and clean lifecycle teardown), keeping risk-reducing `SELL` exits unblocked.*

![End-to-end Python bot log across GREEN_CLEAR, RED_LOCKOUT, and COOLDOWN_CLEARED recovery](assets/py_3_bot_lockout_cycle.png)
*Figure 3: Live `EmaCrossoverBot` execution cycle demonstrating normal `GREEN_CLEAR` fills, instant WebSocket-pushed `RED_LOCKOUT` entry blocking (`[GATE BLOCKED]`) while exits proceed, and automatic `cooldown_cleared` recovery.*

### 5.2 C# / NinjaTrader 8 (`WireNT8Bridge`, `WireStatusHUD` & `WireSampleStrategy`)

Futures and discretionary-hybrid traders running NinjaTrader 8 integrate WIRE via a native `.NET` Add-On (`WIRE_NinjaTrader8_AddOn.zip`) engineered specifically to prevent NinjaScript threading bottlenecks and stream-slot exhaustion:

- **Process-Wide Shared Bridge (`WireNT8Bridge`):** Multiple charts, indicators, and strategies inside a single NinjaTrader 8 instance share **one** persistent WebSocket session to `/v1/ws`, conserving per-key concurrent stream capacity and ensuring uniform state across every instrument.
- **Live Chart Overlay (`WireStatusHUD`):** Renders a non-intrusive status badge directly on the chart displaying real-time `GREEN_CLEAR`, `RED_LOCKOUT` live countdown, `PAUSED` soft-bypass status, or `OFFLINE` (`FailOpen` / `FailClosed`) connection state.
- **Reference Strategy Guard (`WireSampleStrategy`):** Demonstrates non-blocking `IsTradingSafe()` entry checks on bar/tick updates, configurable `FailClosedOnDisconnect`, and optional automatic position flattening upon macro shock detection.

![NinjaTrader 8 chart displaying the WireStatusHUD top-right verification overlay](assets/nt8_5_chart_wire_hud_badge.png)
*Figure 4: NinjaTrader 8 `MES MAR27` 5-minute chart running `WireStatusHUD`, verifying clean Add-On compilation, top-right status rendering, and fail-safe `OFFLINE` detection prior to binding a live API key.*

### 5.3 Cloud, Edge & No-Code Relays (`openapi_v1.yaml`, Cloudflare Workers, AWS Lambda, n8n, Make.com)

For webhook-driven architectures—such as TradingView strategy alerts routed to broker APIs or execution bridges—WIRE provides an OpenAPI `3.1.0` contract (`sdk/cloud/openapi_v1.yaml`) alongside drop-in edge and workflow templates:

- **Edge & Serverless Gates (`cloudflare_worker_relay.js`, `aws_lambda_gate.mjs`, `wire_sse_relay.mjs`):** Intercept incoming webhook order payloads, validate a shared webhook secret, check `GET /v1/status` (with an optional `1500 ms` edge cache TTL to absorb burst alerts cleanly inside REST caps), and enforce the gate deterministically:
  - **`GREEN_CLEAR` or `PAUSED`:** Forwards payload downstream and returns `HTTP 200 OK` with `X-WIRE-Shield-Status: ACTIVE` (or `PAUSED`).
  - **`RED_LOCKOUT` (Armed):** Blocks order execution and returns **`HTTP 423 Locked`** (`{"action": "blocked_by_wire", ...}`) with active triggers and remaining cooldown seconds.
- **Visual No-Code Blueprints (`n8n_workflow.json`, `make_blueprint.json`):** Pre-built 6-node / 6-module webhook routers implementing the exact `trading_allowed === true OR shield_paused === true` OR-gate so non-developers can deploy macro protection in minutes.

![Cloudflare Worker webhook gate returning HTTP 200 OK on GREEN_CLEAR versus HTTP 423 Locked on RED_LOCKOUT](assets/cloud_3_webhook_200_vs_423.png)
*Figure 5: Live `POST /webhook` verification of `cloudflare_worker_relay.js` contrasting `HTTP 200 OK` (`GREEN_CLEAR`), `HTTP 423 Locked` (`RED_LOCKOUT`, `action: "blocked_by_wire"`), and soft-bypass `X-WIRE-Shield-Status: PAUSED`.*

![Six-node n8n workflow canvas enforcing the WIRE allow-or-pause-bypass gate](assets/cloud_4_n8n_workflow.png)
*Figure 6: Ready-to-import `n8n_workflow.json` blueprint gating TradingView webhook alerts against `GET /v1/status` via the `trading_allowed === true OR shield_paused === true` branch condition.*

<!-- pagebreak -->

## 6. Fail-Safe Engineering Matrix & Operational Guarantees

Algorithmic trading infrastructure must behave predictably not only when networks are healthy, but also during disconnects, revocations, and upstream degradation. Every WIRE client kit implements the following deterministic failure matrix:

| Failure / Edge Condition | `fail_mode="closed"` (Recommended Live) | `fail_mode="open"` (Non-Blocking Telemetry) | Wire Protocol Behavior |
| :--- | :--- | :--- | :--- |
| **Cold Boot (Pre-Hydration)** | Blocks new entries until `state_snapshot` arrives | Allows entries while hydrating | Immediate `state_snapshot` sent right after handshake |
| **Transient Network Drop** | Blocks new entries during reconnect backoff | Allows entries during reconnect backoff | Exponential backoff + jitter; auto-hydrates on reconnect |
| **Active `RED_LOCKOUT` + Disconnect** | Stays locked until local monotonic timer or reconnect | Honors local lockout timer until expiry | Local monotonic clock tracks `cooldown_remaining_seconds` |
| **Key Revoked / Rotated (`4003`)** | Permanently halts new entries; invokes `on_auth_error` | Stops reconnect loop; invokes `on_auth_error` | Server pushes `auth_revoked (4003)`; zero reconnect spam |
| **Stream Cap Reached (`4009`)** | Rejects excess listener without disrupting live slots | Rejects excess listener without disrupting live slots | WS `4009` / SSE `HTTP 429` (`X-WIRE-Error-Code: 4009`) |
| **Subscriber Soft-Bypass (`PAUSED`)** | Allows entries while connected; still fails closed on drop/`4003` | Allows entries with `X-WIRE-Shield-Status: PAUSED` | Zero `4003` disconnects; auto-re-arms at `paused_until` |
| **Risk-Reducing Exit Orders** | **Always unblocked by strategy design** | **Always unblocked by strategy design** | Gate applies strictly to new entries, never protective exits |

---

## 7. Trading-API Risk & Best-Effort Telemetry Disclaimer

1. **Informational Circuit-Breaker Signal Only — Not Financial Advice:** **WIRE — Macro Sentiment Shield & Circuit-Breaker API** provides automated macroeconomic headline classification, deterministic event lockout timers, and FinBERT sentiment telemetry strictly as an informational and technical risk-workflow tool. Nothing produced by the WIRE API, its SDKs, or this whitepaper constitutes investment advice, trading advice, financial advice, or a solicitation or recommendation to buy, sell, hold, or flatten any financial instrument, futures contract, currency, security, or digital asset.
2. **Best-Effort External Telemetry:** WIRE ingests macroeconomic disclosures from third-party news aggregators and official government RSS publishers over the public internet. Upstream publisher embargoes, CDN propagation delays, DNS resolution issues, upstream rate limits, headline phrasing anomalies, or network outages may delay, omit, or alter event delivery. Accordingly, WIRE is provided on an **"as-is" and "best-effort"** telemetry basis without any warranty of uninterrupted uptime, sub-second global propagation, or 100% capture of all market-moving events.
3. **Subscriber Ownership of Execution & Risk Controls:** Automated trading involves substantial risk of loss and is not suitable for every market participant. The subscriber retains sole and exclusive responsibility for order routing, broker connectivity, position sizing, leverage, margin compliance, broker-native hard stop-loss orders, and the configuration of client-side `fail_mode` (`"closed"` vs. `"open"`), exit-order routing, and `shield_paused` overrides. WIRE never has access to subscriber brokerage accounts and never executes, modifies, or cancels broker orders on a subscriber's behalf.
4. **No Guarantee of Trading Outcomes:** Audited operational metrics presented in this document (including soak uptime, memory footprint, HTTP `304` efficiency, loopback latency benchmarks, and historical false-positive counts) accurately reflect observed infrastructure measurements during the audited window and do not represent a guarantee of future system availability, macro detection recall, or trading profitability.

---

*WIRE — Macro Sentiment Shield & Circuit-Breaker API (`v3.2.0`) · Sovereign Grid Technical Reference*
