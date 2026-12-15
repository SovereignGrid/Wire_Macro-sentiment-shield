# WIRE — Macro Sentiment Shield & Circuit-Breaker API (Python SDK)

Official Python subscriber SDK (`WireClient` synchronous + `AsyncWireClient` asynchronous) for **WIRE — Macro Sentiment Shield**.

Built for trading bots, execution engines, and risk desks that need an O(1), zero-I/O local order-entry circuit-breaker gate backed by real-time WebSocket/SSE push and REST fallbacks.

## Default Endpoints

| Transport | Default Endpoint | Purpose |
|---|---|---|
| WebSocket | `wss://wire.sovereigngrid.app/v1/ws` | Real-time push (`connection_established`, `state_snapshot`, `macro_event`, `cooldown_cleared`) |
| SSE | `https://wire.sovereigngrid.app/v1/stream` | HTTP/1.1 Server-Sent Events with 15s heartbeats (firewall/proxy-friendly) |
| REST | `https://wire.sovereigngrid.app` | `GET /v1/status`, `GET /v1/logs`, and `get_lockouts(limit=10)` |

All endpoints are configurable via `base_url`, `ws_url`, and `sse_url` for local or staging environments.

## Key Capabilities

- **Strict Header-Only Authentication:** Sends `Authorization: Bearer wire_live_YOUR_API_KEY` by default (or `X-API-Key: wire_live_YOUR_API_KEY` via `auth_header="x-api-key"`). Never sends credentials in query strings or logs raw keys.
- **Immediate State Hydration:** Hydrates local circuit-breaker state immediately from `state_snapshot` after `connection_established` so strategies know active `RED_LOCKOUT` or `GREEN_CLEAR` status before the first live headline arrives.
- **Instant Override Recovery (`cooldown_cleared`):** Immediately restores safe trading state (`GREEN_CLEAR`) and fires `on_cooldown_cleared` when a lockout is cleared.
- **Shield Pause Metadata (`shield_paused` / `is_paused`):** Surfaces `shield_paused` (aliased as `is_paused`) and `paused_until` across `/v1/status`, `state_snapshot`, `macro_event`, and `cooldown_cleared` while keeping `is_trading_safe()` `True` during soft bypass (even if a macro shock triggers `RED_LOCKOUT`).
- **Lockout History (`get_lockouts(limit=10)`):** Queries `GET /v1/logs?status=RED_LOCKOUT&limit=<limit>` (backed by persistent SQLite `lockout_history` on WIRE `v3.2.0+`, surfacing `id`, `trigger_family`, and `source_domain` on `LogEntry`), with automatic client-side fallback filtering (`status == "RED_LOCKOUT"` or `shock_alert is True`) for `v3.1.0` servers.
- **Resilient Reconnect & Error Handling:**
  - `fail_mode="open"` (default) or `fail_mode="closed"` for disconnected/unhydrated order-entry gating.
  - Exponential backoff with jitter on transient disconnects.
  - `4003` / `4001` / `1008` (HTTP `401`/`403`): stops reconnecting immediately and invokes `on_auth_error`.
  - `4009` (WS close `4009` or SSE HTTP `429` + `X-WIRE-Error-Code: 4009`): invokes `on_connection_limit` and halts by default (`stop_on_connection_limit=True`).
  - HTTP `429`: parses `Retry-After` (and rate-limit headers) with optional automatic retry (`retry_on_429=True`) on REST and `Retry-After` pacing on streams.

## Installation

```bash
pip install -e .
```

Or install runtime dependencies directly for standalone module import:

```bash
pip install httpx websockets
```

## 3-Line Quickstarts

### 1. Synchronous Order-Entry Gate

```python
from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY", fail_mode="closed") as wire:
    wire.start(transport="ws")
    wire.wait_until_ready(timeout=5.0)
    print("Safe to trade:", wire.is_trading_safe(), "| Paused:", wire.is_paused)
```

### 2. Async Real-Time Stream

```python
import asyncio
from wire_client import AsyncWireClient

async def main() -> None:
    async with AsyncWireClient("wire_live_YOUR_API_KEY", on_shock_alert=lambda ev: print("LOCKOUT:", ev.headline)) as wire:
        wire.start(transport="ws")
        await wire.wait_until_ready(timeout=5.0)
        print("Status:", wire.get_cached_state().status, "| Safe:", wire.is_trading_safe())

asyncio.run(main())
```

### 3. Recent Lockouts & Shield Pause Inspection

```python
from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY") as wire:
    status = wire.get_status()
    lockouts = wire.get_lockouts(limit=10)
    print(f"status={status.status} paused={wire.is_paused} paused_until={wire.paused_until} lockouts={len(lockouts)}")
```

See the [`examples/`](examples/) directory for runnable scripts.

## Testing

```bash
pytest tests/test_wire_client.py -v
```
