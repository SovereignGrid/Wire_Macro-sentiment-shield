<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/wire-wordmark-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/wire-wordmark-light.png">
    <img alt="WIRE — Macro Sentiment Shield" src="assets/wire-wordmark-light.png" width="520">
  </picture>
</p>

<h1 align="center">WIRE — Macro Sentiment Shield &amp; Circuit-Breaker API</h1>

<p align="center">
  <strong>Real-time macroeconomic circuit-breaker &amp; FinBERT sentiment telemetry for algorithmic trading bots, NinjaTrader 8 strategies, and cloud webhook relays.</strong>
</p>

<p align="center">
  <a href="WHITEPAPER.md"><img src="https://img.shields.io/badge/Release-v3.2.0-D4AF37?style=flat-square" alt="Release v3.2.0"></a>
  <a href="openapi_v1.yaml"><img src="https://img.shields.io/badge/OpenAPI-3.1.0-0F172A?style=flat-square" alt="OpenAPI 3.1.0"></a>
  <a href="docs/WHITEPAPER.pdf"><img src="https://img.shields.io/badge/Soak%20Audited-183.90h%20%C2%B7%200%20Crashes%20%C2%B7%200%20FP-16A34A?style=flat-square" alt="Soak Audited 183.90h"></a>
  <a href="#v320-1515-feed-architecture"><img src="https://img.shields.io/badge/Live%20Feeds-15%2F15%20Dual--Loop-2563EB?style=flat-square" alt="15/15 Dual-Loop Feeds"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT%20%2B%20Telemetry%20Disclaimer-64748B?style=flat-square" alt="License"></a>
</p>

<p align="center">
  <a href="WHITEPAPER.md">Technical Whitepaper (Markdown)</a> ·
  <a href="docs/WHITEPAPER.pdf">Whitepaper PDF</a> ·
  <a href="docs/HOW_TO_USE_AND_DASHBOARD_GUIDE.md">Dashboard &amp; Usage Guide</a> ·
  <a href="docs/PYTHON_QUICKSTART.md">Python Guide</a> ·
  <a href="docs/NINJATRADER8_CSHARP_GUIDE.md">NinjaTrader 8 / C# Guide</a> ·
  <a href="docs/CLOUD_NOCODE_GUIDE.md">Cloud &amp; Universal Webhooks</a> ·
  <a href="docs/TROUBLESHOOTING_AND_FAQ.md">Troubleshooting &amp; FAQ</a> ·
  <a href="openapi_v1.yaml">OpenAPI 3.1.0 Spec</a>
</p>

<p align="center">
  <img src="assets/wire-og-card-1200x630.png" alt="WIRE — Macro Sentiment Shield Overview" width="100%">
</p>

### 60-Second Live Walkthrough (`v3.2.0` — Silent 1080p60)

<p align="center">
  <a href="https://sovereigngrid.app/wire#demo">
    <img src="assets/wire_launch_poster_1080p.png" alt="Watch the 60-second WIRE v3.2.0 live walkthrough (Shield Control Card, Python SDK, NinjaTrader 8, Universal HTTP Webhooks, and 8-Day Audited Soak)" width="100%">
  </a>
  <br>
  <sub>
    <strong>&#9654; Watch the 60-second silent 1080p60 walkthrough on <a href="https://sovereigngrid.app/wire#demo">sovereigngrid.app/wire#demo</a></strong> — Live Shield Control Card (<code>GREEN_CLEAR</code> &rarr; <code>RED_LOCKOUT</code> &rarr; <code>PAUSED</code> soft bypass &rarr; <code>Resume</code>), Python gate, NinjaTrader 8 HUD, Universal HTTP Webhooks, and audited 183.90h soak scorecard.
  </sub>
</p>

---

## Why WIRE?

Algorithmic trading systems (futures `ES`/`NQ`/`MES`/`MNQ`, FX, rates, equities, and crypto) break down in the first seconds after scheduled Tier-1 US releases (**NFP**, **CPI**, **Core PCE**, **FOMC**, **PPI**, **GDP**, **Retail Sales**, **JOLTS**) and unscheduled policy shocks (**tariffs**, **emergency central-bank actions**, **systemic halts**). Liquidity vanishes, spreads blow out, and bots keep firing new entries into whipsaw chop.

**WIRE** runs as a dedicated external circuit-breaker beside your execution logic:

- **Deterministic Layer-1 Shock Gate (`RED_LOCKOUT`):** Scans incoming headlines *first* and fans out pre-serialized `RED_LOCKOUT` frames (`300s` or `600s` cooldown) over WebSockets (`/v1/ws`) and SSE (`/v1/stream`) before disk persistence or Layer-2 inference.
- **CPU-Pinned Layer-2 FinBERT Sentiment (`GREEN_SCORED`):** Emits normalized `directional_bias` in `[-1.0, +1.0]` for non-shock macro headlines.
- **Zero-I/O Hot-Path Gating:** Official SDKs maintain an in-memory state cache (`wire.is_trading_safe()` / `WireNT8Bridge.IsTradingSafe`) so entry gating adds `O(1)` overhead while keeping **risk-reducing exits and broker-native stops unblocked**.
- **Soft-Bypass Shield Control (`shield_paused`):** Pause or resume enforcement per API key from the `sovereigngrid.app` subscriber console with zero `4003` disconnects and automatic UTC `paused_until` re-arming.

---

## Audited 8-Day Production Soak & `v3.2.0` Benchmarks

Before freezing `v3.2.0`, the WIRE engine completed an audited **`183.90-hour`** (`7d 15h 54m`) continuous live production soak (`2026-12-05` → `2026-12-13`):

| Audited Reliability Metric | Production Result | Verdict |
| :--- | :--- | :---: |
| **Continuous Soak Duration** | **`183.90 hours`** (`168.00h` strict Sun–Sun rolling window) | **PASS** |
| **Crash Restarts & Engine Errors** | **`0` crashes · `0` engine errors · `0` ASGI `500`s** | **PASS** |
| **`RED_LOCKOUT` False Positives** | **`0` false positives** across `833` live headlines (`100.0%` precision) | **PASS** |
| **Peak Resident Memory** | **`436.55 MB`** (`29.10%` of `1,500 MB` cap with `ProsusAI/finbert` loaded) | **PASS** |
| **HTTP `304` / XML Parse-Skip Efficiency** | **`99.46%` HTTP `304`** · **`99.70%` XML skip** across `2,561,327` polls | **PASS** |
| **Local Loopback API Gate Latency** | **`0.900 ms` p50 · `1.167 ms` p95 · `1.300 ms` p99** | **PASS** |
| **Direct Official FOMC Catch Latency** | **`8 seconds`** (`federalreserve.gov`) | **PASS** |
| **Active Live Feed Coverage (`v3.2.0`)** | **`15/15` feeds** (Dual Isolated Loops: `7` Direct US Gov + `8` Macro Wires) | **PASS** |

<p align="center">
  <img src="assets/wire-soak-scorecard-light.png" alt="WIRE Audited 8-Day Production Soak Scorecard" width="100%">
</p>

### `v3.2.0` `15/15` Feed Architecture & Latency Profile

WIRE `v3.2.0` separates **7 direct official US government feeds** (Federal Reserve, BLS CPI/NFP/PPI/JOLTS, BEA Core PCE/GDP, US Census Retail Sales) from **8 breaking macro/FX wires** (MarketWatch, Investing.com ×4, ForexLive, CNBC ×2) into two isolated async loops so third-party media wires can never head-of-line block primary government prints.

<p align="center">
  <img src="assets/wire-architecture-light.png" alt="WIRE v3.2.0 End-to-End Architecture Diagram" width="100%">
</p>

<p align="center">
  <img src="assets/wire-latency-efficiency-light.png" alt="WIRE Local API Gate Latency Percentiles and Upstream Feed Efficiency" width="100%">
</p>

---

## Multi-Platform Quickstarts (`v3.2.0`)

All official SDKs connect to `https://wire.sovereigngrid.app` (`wss://wire.sovereigngrid.app/v1/ws`), authenticate strictly via headers (`Authorization: Bearer wire_live_YOUR_API_KEY` or `X-API-Key`), enforce the universal soft-bypass rule `trading_allowed == true OR shield_paused == true`, and halt cleanly on `4003` revocation without reconnect spam.

<details open>
<summary><strong>Python SDK (<code>sdk/python/</code> — Sync &amp; Async WebSocket/SSE/REST)</strong></summary>

```bash
pip install -e ./sdk/python
```

```python
from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY", fail_mode="closed") as wire:
    wire.start(transport="ws")
    wire.wait_until_ready(timeout=5.0)

    if wire.is_trading_safe():
        # Safe to open new entries (GREEN_CLEAR or shield_paused soft-bypass)
        print("ENTRY ALLOWED | paused:", wire.is_paused)
    else:
        # RED_LOCKOUT (or disconnected under fail_mode="closed") — keep exits unblocked
        print("ENTRY BLOCKED | status:", wire.get_cached_state().status)

    recent_lockouts = wire.get_lockouts(limit=10)
```

Full walkthrough & bot integration diff: **[Python Quickstart Guide](docs/PYTHON_QUICKSTART.md)** · **[SDK README](sdk/python/README.md)**

</details>

<details>
<summary><strong>C# / .NET &amp; NinjaTrader 8 (<code>sdk/csharp/</code> — Zero-Dependency + Shared Bridge + Live HUD)</strong></summary>

Build the 3-click importable NinjaTrader 8 Add-On archive (`Info.xml` + `manifest.xml` + `AddOns/Indicators/Strategies`):

```bash
python3 sdk/csharp/build_nt8_zip.py --output dist/WIRE_NinjaTrader8_AddOn.zip
```

Gate any NinjaTrader 8 strategy using the process-wide shared WebSocket bridge (`WireNT8Bridge` — 1 shared stream across all charts, HUDs, and strategies):

```csharp
// In OnStateChange() -> State.DataLoaded:
WireNT8Bridge.Acquire(apiKey, "https://wire.sovereigngrid.app", WireFailMode.Closed);

// In OnBarUpdate() before opening new entries (never block protective exits):
if (!WireNT8Bridge.IsTradingSafe)
    return;
```

Full 3-click import guide, `WireStatusHUD` setup & standalone `.NET` examples: **[NinjaTrader 8 & C# Guide](docs/NINJATRADER8_CSHARP_GUIDE.md)** · **[SDK README](sdk/csharp/README.md)**

</details>

<details>
<summary><strong>Cloud, Serverless &amp; Universal HTTP Webhooks (<code>sdk/cloud/</code> — Connects to Any HTTP Webhook)</strong></summary>

Run a zero-dependency Node.js 18+/22+ SSE smoke test against `https://wire.sovereigngrid.app`:

```bash
WIRE_API_KEY="wire_live_YOUR_API_KEY" \
WIRE_BASE_URL="https://wire.sovereigngrid.app" \
  node sdk/cloud/wire_sse_relay.mjs --smoke
```

Or gate **any HTTP webhook pipeline** (TradingView, TrendSpider, PineConnector, 3Commas, WunderTrading, Zapier, Make.com, n8n, Cloudflare Workers, AWS Lambda, or custom JSON `POST` webhooks) with `sdk/cloud/cloudflare_worker_relay.js` or `sdk/cloud/aws_lambda_gate.mjs`:
- **`GREEN_CLEAR` / `PAUSED`:** Forwards payload downstream (`HTTP 200 OK`, `X-WIRE-Shield-Status: ACTIVE` or `PAUSED`).
- **`RED_LOCKOUT` (Armed):** Blocks order execution (`HTTP 423 Locked`, `{"action": "blocked_by_wire", ...}`).

Full Universal Webhook Architecture, Cloudflare, Lambda, n8n &amp; Make.com blueprints: **[Cloud &amp; Universal Webhook Guide](docs/CLOUD_NOCODE_GUIDE.md)** · **[SDK README](sdk/cloud/README.md)**

</details>

---

## Documentation & Release Artifacts

| Document / Artifact | Description |
| :--- | :--- |
| **[WHITEPAPER.md](WHITEPAPER.md)** | Full technical architecture, audited 8-day soak scorecard, dual-loop `15/15` feed design, fail-safe matrix, and security model. |
| **[docs/WHITEPAPER.pdf](docs/WHITEPAPER.pdf)** | Print-ready PDF edition of the `v3.2.0` Technical Whitepaper. |
| **[docs/HOW_TO_USE_AND_DASHBOARD_GUIDE.md](docs/HOW_TO_USE_AND_DASHBOARD_GUIDE.md)** | `sovereigngrid.app` WIRE Shield Control Card manual (`GREEN_CLEAR`, `RED_LOCKOUT`, `PAUSED` soft bypass, atomic Key Rotation, `fail_mode` matrix, and code patterns). |
| **[docs/PYTHON_QUICKSTART.md](docs/PYTHON_QUICKSTART.md)** | End-to-end Python bot integration guide with 5 verified walkthrough screenshots (`WireClient`, `AsyncWireClient`, `4003` halt, `pytest`). |
| **[docs/NINJATRADER8_CSHARP_GUIDE.md](docs/NINJATRADER8_CSHARP_GUIDE.md)** | 3-click NinjaTrader 8 Add-On import, `WireStatusHUD` chart overlay, `WireSampleStrategy`, and standalone `.NET` integration (7 screenshots). |
| **[docs/CLOUD_NOCODE_GUIDE.md](docs/CLOUD_NOCODE_GUIDE.md)** | Universal HTTP Webhook Architecture + Cloudflare Workers, AWS Lambda (`HTTP 200` vs `HTTP 423 Locked`), Node SSE relay, n8n, and Make.com blueprints (5 screenshots). |
| **[docs/TROUBLESHOOTING_AND_FAQ.md](docs/TROUBLESHOOTING_AND_FAQ.md)** | Step-1 `/health` diagnostics, `4001`/`4003`/`4009`/`423`/`429` resolution playbooks, SSE `15s` heartbeats & proxy buffering, NT8 `F5`/`Sim101`, TLS/proxy fixes, and FAQ. |
| **[openapi_v1.yaml](openapi_v1.yaml)** | Canonical OpenAPI `3.1.0` contract for `/health`, `/v1/status`, `/v1/logs`, `/v1/stream`, and `/v1/ws` (synced with [`sdk/cloud/openapi_v1.yaml`](sdk/cloud/openapi_v1.yaml)). |
| **[CHECKSUMS.sha256](CHECKSUMS.sha256)** | SHA-256 verification checksums for all public documentation (`WHITEPAPER.{md,pdf}` and all 5 guides), OpenAPI contract, and core SDK artifacts. |

---

## Release Metadata & Public API Summary

| Field | Specification |
| :--- | :--- |
| **Release Version** | `v3.2.0` (`API v1` · OpenAPI `3.1.0`) |
| **Production Base URL** | `https://wire.sovereigngrid.app` · `wss://wire.sovereigngrid.app` |
| **Subscriber Console** | `https://sovereigngrid.app` |
| **Public Endpoints** | `GET/HEAD /health`, `GET /v1/status`, `GET /v1/logs`, `GET /v1/stream` (SSE), `GET /v1/ws` (WebSocket) |
| **Capacity Tiers** | **Standard:** `1` shared stream · `60` req/min \| **Pro:** `3` shared streams · `180` req/min \| **Firm:** `5` shared streams · `300` req/min |
| **Deterministic Codes** | `401`/`4001` auth error · `403`/`4003` revoked (halt reconnect) · `429`/`4009` stream cap · `429 Retry-After` REST limit · `423` cloud gate lockout |

---

## Risk & Telemetry Disclaimer

**Informational Circuit-Breaker Signal Only — Not Financial Advice:** WIRE provides automated macroeconomic headline classification, deterministic event lockout timers, and FinBERT sentiment telemetry strictly as an informational and technical risk-workflow tool. Nothing in this repository or returned by the WIRE API constitutes investment, trading, or financial advice, nor a recommendation to buy, sell, hold, or flatten any instrument. Telemetry is delivered on an **"as-is" and "best-effort"** basis over public news and government RSS feeds. Subscribers retain sole responsibility for order routing, broker connectivity, position sizing, broker-native stop-losses, `fail_mode` selection, exit-order routing, and `shield_paused` overrides. See **[LICENSE](LICENSE)** for full terms.
