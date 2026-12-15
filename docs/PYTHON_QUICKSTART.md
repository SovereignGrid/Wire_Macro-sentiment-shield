# Python & Quant Quickstart — WIRE — Macro Sentiment Shield & Circuit-Breaker API

**WIRE — Macro Sentiment Shield** protects Python trading bots, execution engines, and quantitative research desks from unexpected macro volatility spikes. The official Python SDK (`wire-sdk` v`3.2.0`) maintains an in-memory, thread-safe circuit-breaker state machine backed by real-time WebSocket (`wss://wire.sovereigngrid.app/v1/ws`) or Server-Sent Events (`https://wire.sovereigngrid.app/v1/stream`) push plus REST endpoints (`https://wire.sovereigngrid.app`).

Checking whether a new order entry is permitted (`wire.is_trading_safe()`) runs in **O(1) time with zero network or disk I/O** on your hot tick path.

---

## 1. Prerequisites, Endpoints & Installation

### Requirements

| Requirement | Specification |
| :--- | :--- |
| **Python** | `>= 3.10` (verified on Python `3.10`, `3.11`, `3.12`) |
| **Runtime Dependencies** | `httpx>=0.25.0`, `websockets>=12.0` |
| **Dev / Test Extras** | `pytest>=8.0.0` (optional `[dev]` extra) |
| **WIRE API Key** | Active subscriber key from `sovereigngrid.app` (placeholder: `wire_live_YOUR_API_KEY`) |

### Default Production Endpoints & Tier Caps

| Transport | Default Production Endpoint | Purpose |
| :--- | :--- | :--- |
| **WebSocket** | `wss://wire.sovereigngrid.app/v1/ws` | Sub-millisecond push (`connection_established`, `state_snapshot`, `macro_event`, `cooldown_cleared`) |
| **SSE** | `https://wire.sovereigngrid.app/v1/stream` | HTTP/1.1 Server-Sent Events with 15s heartbeats (firewall/proxy-friendly) |
| **REST** | `https://wire.sovereigngrid.app` | `GET /v1/status`, `GET /v1/logs`, and `get_lockouts(limit=10)` |

| Plan Tier | Shared Concurrent Streams (WS + SSE) | REST Rate Limit (60s Sliding Window) |
| :--- | :--- | :--- |
| **Standard** | `1` concurrent session total across `/v1/ws` and `/v1/stream` | `60` REST requests / minute |
| **Pro** | `3` concurrent sessions total across `/v1/ws` and `/v1/stream` | `180` REST requests / minute |
| **Firm** | `5` concurrent sessions total across `/v1/ws` and `/v1/stream` | `300` REST requests / minute |

> **Important:** WebSocket and SSE connections share a single per-key concurrency pool. Share one `WireClient` or `AsyncWireClient` instance across strategies in the same process rather than opening a separate socket per symbol.

### Installation

The package metadata lives in [`sdk/python/pyproject.toml`](../sdk/python/pyproject.toml) (`name = "wire-sdk"`, `version = "3.2.0"`, exposing module `wire_client`).

**Editable local install (recommended when working from this repository):**

```bash
# From the repository root:
pip install -e sdk/python

# Or include pytest for offline unit verification:
pip install -e "sdk/python[dev]"
```

**Or from inside `sdk/python/`:**

```bash
cd sdk/python
pip install -e .
```

**Standalone module usage (if vendoring `wire_client.py` directly into your bot repo):**

```bash
pip install "httpx>=0.25.0" "websockets>=12.0"
```

Verify the offline SDK test suite passes before touching live keys:

```bash
pytest sdk/python/tests/test_wire_client.py -v
```

---

## 2. Environment Setup & 60-Second Sanity Check

Never hardcode API keys in source control or print them to logs. Export your subscriber key into an environment variable:

```bash
# Linux / macOS
export WIRE_API_KEY="wire_live_YOUR_API_KEY"
```

```powershell
# Windows PowerShell
$env:WIRE_API_KEY = "wire_live_YOUR_API_KEY"
```

### 60-Second Connection Sanity Check

Save or run the snippet below to verify REST authentication, WebSocket handshake (`connection_established`), immediate `state_snapshot` hydration, and your active tier limits:

```python
import os
from wire_client import WireClient, WireAuthError, WireConnectionLimitError

api_key = os.environ["WIRE_API_KEY"]  # e.g. "wire_live_YOUR_API_KEY"

with WireClient(
    api_key,
    fail_mode="closed",
    on_connected=lambda info: print(
        f"[CONNECTED] transport={info.transport} plan={info.plan} "
        f"sessions={info.active_connections}/{info.max_connections}"
    ),
    on_auth_error=lambda err: print(f"[AUTH ERROR {err.code}] {err.message}"),
    on_connection_limit=lambda err: print(f"[LIMIT ERROR {err.code}] {err.message}"),
) as wire:
    # 1. Verify header-only REST /v1/status
    rest_state = wire.get_status()
    print(
        f"[REST] status={rest_state.status} trading_allowed={rest_state.trading_allowed} "
        f"bias={rest_state.directional_bias:+.2f} paused={rest_state.is_paused}"
    )

    # 2. Verify real-time WebSocket stream & immediate state_snapshot hydration
    wire.start(transport="ws")
    ready = wire.wait_until_ready(timeout=5.0)
    cached = wire.get_cached_state()
    print(
        f"[WS] hydrated={ready} connected={wire.is_connected} "
        f"safe_to_trade={wire.is_trading_safe()} status={cached.status} "
        f"cooldown_remaining={cached.cooldown_remaining_seconds}s"
    )
```

Expected output on a healthy connection:

```text
[REST] status=GREEN_CLEAR trading_allowed=True bias=+0.14 paused=False
[CONNECTED] transport=ws plan=pro sessions=1/5
[WS] hydrated=True connected=True safe_to_trade=True status=GREEN_CLEAR cooldown_remaining=0s
```

![Terminal window running the 60-second WIRE Python SDK sanity check showing REST GREEN_CLEAR, WebSocket connection_established, and hydrated=True safe_to_trade=True](../assets/py_1_sanity_check.png)

*Figure 1 — 60-second Python SDK sanity check verifying header-only REST `/v1/status`, WebSocket `/v1/ws` handshake, and immediate `hydrated=True` / `safe_to_trade=True` state hydration (`WIRE_API_KEY="wire_live_YOUR_API_KEY"` placeholder only).*

---

## 3. Step-by-Step: Where to Insert the Code in Your Trading Bot

Most Python trading bots follow a standard three-stage lifecycle:

1. **Startup:** Initialize strategy state and connect to market data / broker.
2. **Hot Loop (`on_tick()` / `on_bar()`):** Update indicators, detect entry signals, and route orders via `submit_order()`.
3. **Shutdown:** Disconnect cleanly and release threads/sockets.

You integrate **WIRE — Macro Sentiment Shield** at three exact insertion points:

- **Startup:** Construct `WireClient(..., fail_mode="closed")`, call `wire.start(transport="ws")`, and call `wire.wait_until_ready(timeout=5.0)` before accepting ticks.
- **Entry Gate (inside `on_tick()` / `enter_position()`):** Call `if not self.wire.is_trading_safe(): return` right before submitting **new entry** orders. Always allow risk-reducing exits and stop-losses to execute unconditionally!
- **Shutdown (`finally` or `with` block):** Call `self.wire.close()` so the background WebSocket thread sends a clean close frame (`1000`) and frees your concurrent session slot immediately.

### Before: Unprotected EMA Crossover Bot

```python
import time


class EmaCrossoverBot:
    def __init__(self, symbol: str = "ES") -> None:
        self.symbol = symbol
        self.fast_ema: float | None = None
        self.slow_ema: float | None = None
        self.position: int = 0  # +1 long, -1 short, 0 flat

    def _update_emas(self, price: float) -> None:
        if self.fast_ema is None or self.slow_ema is None:
            self.fast_ema = price
            self.slow_ema = price
            return
        self.fast_ema = 0.25 * price + 0.75 * self.fast_ema
        self.slow_ema = 0.08 * price + 0.92 * self.slow_ema

    def submit_order(self, side: str, qty: int, price: float) -> None:
        # Replace with your broker / execution adapter (IBKR, Alpaca, CCXT, etc.)
        print(f"[ORDER] {side} {qty} {self.symbol} @ {price:.2f}")
        self.position += qty if side == "BUY" else -qty

    def on_tick(self, price: float) -> None:
        self._update_emas(price)
        assert self.fast_ema is not None and self.slow_ema is not None

        # Risk-reducing exit (always allowed)
        if self.position > 0 and self.fast_ema < self.slow_ema:
            self.submit_order("SELL", abs(self.position), price)
            return

        # New entry signal (UNPROTECTED — fires straight into macro shocks!)
        if self.position == 0 and self.fast_ema > self.slow_ema:
            self.submit_order("BUY", 1, price)

    def run(self, price_feed: list[float]) -> None:
        for price in price_feed:
            self.on_tick(price)
            time.sleep(0.25)
```

### After: WIRE-Protected EMA Crossover Bot

Notice how minimal the diff is — **zero I/O is added to `on_tick()`**, and risk-reducing exits continue to work normally during a lockout:

```python
import os
import time
from wire_client import (
    CooldownCleared,
    MacroEvent,
    WireAuthError,
    WireClient,
    WireConnectionLimitError,
)


class EmaCrossoverBot:
    def __init__(self, symbol: str = "ES", wire_api_key: str | None = None) -> None:
        self.symbol = symbol
        self.fast_ema: float | None = None
        self.slow_ema: float | None = None
        self.position: int = 0
        self._halt_requested = False

        # [INSERT 1] Create a single thread-safe WireClient for this bot process
        api_key = wire_api_key or os.environ["WIRE_API_KEY"]
        self.wire = WireClient(
            api_key,
            fail_mode="closed",  # Block new entries if disconnected, unhydrated, or revoked
            on_shock_alert=self._on_wire_shock,
            on_cooldown_cleared=self._on_wire_cleared,
            on_auth_error=self._on_wire_auth_error,
            on_connection_limit=self._on_wire_cap_error,
        )

    # --- WIRE Event Callbacks (invoked on background thread) ---
    def _on_wire_shock(self, ev: MacroEvent) -> None:
        print(
            f"[WIRE SHOCK LOCKOUT] status={ev.status} cooldown={ev.cooldown_remaining_seconds}s "
            f"bias={ev.directional_bias:+.2f} triggers={ev.matched_triggers} | {ev.headline}"
        )

    def _on_wire_cleared(self, cl: CooldownCleared) -> None:
        print(f"[WIRE LOCKOUT CLEARED] reason={cl.reason} status={cl.status}")

    def _on_wire_auth_error(self, err: WireAuthError) -> None:
        print(f"[WIRE FATAL AUTH {err.code}] {err.message} — halting new entries; rotate key.")
        self._halt_requested = True

    def _on_wire_cap_error(self, err: WireConnectionLimitError) -> None:
        print(
            f"[WIRE SESSION CAP {err.code}] {err.message} "
            f"(active={err.active_connections}/{err.max_connections})"
        )

    def _update_emas(self, price: float) -> None:
        if self.fast_ema is None or self.slow_ema is None:
            self.fast_ema = price
            self.slow_ema = price
            return
        self.fast_ema = 0.25 * price + 0.75 * self.fast_ema
        self.slow_ema = 0.08 * price + 0.92 * self.slow_ema

    def submit_order(self, side: str, qty: int, price: float) -> None:
        print(f"[ORDER] {side} {qty} {self.symbol} @ {price:.2f}")
        self.position += qty if side == "BUY" else -qty

    def enter_long(self, qty: int, price: float) -> bool:
        # [INSERT 2] O(1), zero-I/O circuit-breaker gate directly before new entries
        if not self.wire.is_trading_safe():
            st = self.wire.get_cached_state()
            print(
                f"[GATE BLOCKED] Skipping BUY {qty} {self.symbol} @ {price:.2f} | "
                f"status={st.status} connected={self.wire.is_connected} "
                f"cooldown={st.cooldown_remaining_seconds}s triggers={st.matched_triggers}"
            )
            return False

        if self.wire.is_paused:
            print(f"[WIRE SOFT BYPASS] Shield paused until {self.wire.paused_until or 'manual resume'}")

        self.submit_order("BUY", qty, price)
        return True

    def on_tick(self, price: float) -> None:
        self._update_emas(price)
        assert self.fast_ema is not None and self.slow_ema is not None

        # Risk-reducing exit: ALWAYS allowed even during RED_LOCKOUT
        if self.position > 0 and self.fast_ema < self.slow_ema:
            self.submit_order("SELL", abs(self.position), price)
            return

        # New entry: routed through the WIRE circuit-breaker gate
        if self.position == 0 and self.fast_ema > self.slow_ema:
            self.enter_long(1, price)

    def run(self, price_feed: list[float]) -> None:
        # [INSERT 3] Clean startup hydration + guaranteed shutdown in finally
        try:
            self.wire.start(transport="ws")  # Use transport="sse" behind strict HTTP proxies
            if not self.wire.wait_until_ready(timeout=5.0):
                print(
                    f"[WIRE WARN] Initial state_snapshot timed out "
                    f"(fail_mode={self.wire.fail_mode!r}, last_error={self.wire.last_error})"
                )

            for price in price_feed:
                if self._halt_requested:
                    break
                self.on_tick(price)
                time.sleep(0.25)
        finally:
            self.wire.close()  # Closes WS/SSE cleanly and releases your concurrency slot
```

![Side-by-side code diff comparing unprotected EmaCrossoverBot with WIRE-protected EmaCrossoverBot using WireClient fail_mode='closed', is_trading_safe() entry gate, start()/wait_until_ready(), and finally close()](../assets/py_2_bot_diff.png)

*Figure 2 — Before/after diff of `EmaCrossoverBot` showing the 3 minimal WIRE integration points (`WireClient`, `is_trading_safe()` entry gate, and `start()` / `finally: close()`), while keeping risk-reducing `SELL` exits unblocked.*

![Live Python bot log output showing GREEN_CLEAR entries, instantaneous WIRE SHOCK LOCKOUT and GATE BLOCKED skips while risk-reducing SELL exits run, and COOLDOWN_CLEARED recovery](../assets/py_3_bot_lockout_cycle.png)

*Figure 3 — Live `EmaCrossoverBot` runtime log across `GREEN_CLEAR` entries, `RED_LOCKOUT` entry blocking (`[GATE BLOCKED]` while risk-reducing exits execute), and `cooldown_cleared` recovery.*

---

## 4. Sync (`WireClient`) vs. Async (`AsyncWireClient`) Patterns

Choose the client that matches your execution framework:

| Feature | `WireClient` (Synchronous) | `AsyncWireClient` (Asynchronous) |
| :--- | :--- | :--- |
| **Best For** | Scripts, Backtrader, IBKR sync wrappers, multiprocessing bots, threaded engines | `asyncio` execution loops, FastAPI/Starlette services, CCXT Pro, multi-venue async bots |
| **Streaming Mechanism** | `start(transport="ws"\|"sse")` spawns a lightweight daemon thread running `AsyncWireClient` | `start(transport="ws"\|"sse")` creates an `asyncio.Task` on your event loop (or `await run_ws()` / `await run_sse()`) |
| **Context Manager** | `with WireClient(...) as wire:` (calls `close()`) | `async with AsyncWireClient(...) as wire:` (calls `await aclose()`) |
| **O(1) Local Gate** | `wire.is_trading_safe()` (sync, thread-safe, zero I/O) | `wire.is_trading_safe()` (sync, thread-safe, zero I/O) |
| **Cached State** | `wire.get_cached_state() -> WireState` | `wire.get_cached_state() -> WireState` |
| **REST Calls** | `wire.get_status(...)`, `wire.get_logs(...)`, `wire.get_lockouts(...)` | `await wire.get_status(...)`, `await wire.get_logs(...)`, `await wire.get_lockouts(...)` |
| **Callbacks** | Synchronous functions `Callable[[Model], None]` | Sync functions **or** `async def` coroutines |

### Exact Constructor Parameters (`WireClient` & `AsyncWireClient`)

Both classes share identical constructor arguments:

```python
# Identical __init__ signature for both WireClient and AsyncWireClient:
def __init__(
    self,
    api_key: str,
    *,
    base_url: str = "https://wire.sovereigngrid.app",   # DEFAULT_BASE_URL
    ws_url: str | None = None,                          # defaults to wss://<base_url>/v1/ws
    sse_url: str | None = None,                         # defaults to <base_url>/v1/stream
    fail_mode: Literal["open", "closed"] = "open",
    auth_header: Literal["bearer", "x-api-key"] = "bearer",
    reconnect_base_delay: float = 1.0,
    reconnect_max_delay: float = 30.0,
    ws_ping_interval: float = 20.0,
    ws_ping_timeout: float = 10.0,
    sse_read_timeout: float = 45.0,
    rest_timeout: float = 10.0,
    stop_on_connection_limit: bool = True,
    on_connected=None,          # (ConnectionInfo) -> None
    on_disconnected=None,       # (Optional[WireError]) -> None
    on_state_changed=None,      # (WireState) -> None
    on_macro_event=None,        # (MacroEvent) -> None
    on_shock_alert=None,        # (MacroEvent) -> None
    on_cooldown_cleared=None,   # (CooldownCleared) -> None
    on_heartbeat=None,          # (Dict[str, Any]) -> None
    on_auth_error=None,         # (WireAuthError) -> None
    on_connection_limit=None,   # (WireConnectionLimitError) -> None
) -> None: ...
```

### Properties & Methods Reference

- **Properties (both clients):**
  - `wire.is_connected -> bool` — `True` while WS/SSE is actively connected.
  - `wire.shield_paused -> bool` / `wire.is_paused -> bool` — `True` while the WIRE Shield soft-bypass pause is active.
  - `wire.paused_until -> Optional[str]` — UTC ISO-8601 expiry timestamp for `shield_paused`, or `None` when unpaused or paused indefinitely.
  - `wire.last_error -> Optional[WireError]` — Most recent auth, concurrency-limit, or HTTP error.
  - `wire.state -> WireStateTracker` — Underlying thread-safe local state machine.
- **Methods:**
  - `is_trading_safe() -> bool` — O(1) local gate honoring active cooldown timers, `shield_paused` soft bypass, and `fail_mode`.
  - `get_cached_state() -> WireState` — Snapshot of local state (`trading_allowed`, `status`, `shock_alert`, `cooldown_remaining_seconds`, `directional_bias`, `last_headline`, `matched_triggers`, `shield_paused`, `is_paused`, `paused_until`, `hydrated`, etc.).
  - `get_status(*, retry_on_429: bool = False) -> WireState` — Calls `GET /v1/status` and hydrates local state.
  - `get_logs(limit: int = 20, *, status: Optional[str] = None, retry_on_429: bool = False) -> LogsResponse` — Calls `GET /v1/logs` (`limit` clamped to `1..500`).
  - `get_lockouts(limit: int = 10, *, retry_on_429: bool = False) -> List[LogEntry]` — Fetches recent `RED_LOCKOUT` events (see Section 5).
  - `start(*, transport: Literal["ws", "sse"] = "ws")` — Starts background streaming (`None` on `WireClient`, `asyncio.Task[None]` on `AsyncWireClient`).
  - `wait_until_ready(timeout: float = 10.0) -> bool` — Waits for initial `state_snapshot` hydration (`await` on `AsyncWireClient`).
  - `stop(...)` & `close()` / `await aclose()` — Graceful shutdown.

### Pattern A: Synchronous Entry Gate (`WireClient`)

Runnable example: [`sdk/python/examples/sync_entry_gate.py`](../sdk/python/examples/sync_entry_gate.py)

```python
from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY", fail_mode="closed") as wire:
    wire.start(transport="ws")
    wire.wait_until_ready(timeout=5.0)
    if wire.is_trading_safe():
        print("Safe to submit entry | Status:", wire.get_cached_state().status)
```

### Pattern B: Async Real-Time Stream with Coroutine Callbacks (`AsyncWireClient`)

Runnable example: [`sdk/python/examples/async_stream.py`](../sdk/python/examples/async_stream.py)

```python
import asyncio
import os
from wire_client import (
    AsyncWireClient,
    CooldownCleared,
    MacroEvent,
    WireAuthError,
    WireState,
)


async def on_shock(ev: MacroEvent) -> None:
    print(
        f"[SHOCK] {ev.headline} | bias={ev.directional_bias:+.2f} "
        f"| cooldown={ev.cooldown_seconds}s | triggers={ev.matched_triggers}"
    )


async def on_state(st: WireState) -> None:
    print(f"[STATE] status={st.status} allowed={st.trading_allowed} paused={st.is_paused}")


async def on_cleared(cl: CooldownCleared) -> None:
    print(f"[CLEARED] reason={cl.reason} cleared_by={cl.cleared_by}")


def on_auth_err(err: WireAuthError) -> None:
    print(f"[FATAL AUTH {err.code}] {err.message}")


async def main() -> None:
    api_key = os.environ.get("WIRE_API_KEY", "wire_live_YOUR_API_KEY")
    async with AsyncWireClient(
        api_key,
        fail_mode="closed",
        on_shock_alert=on_shock,
        on_state_changed=on_state,
        on_cooldown_cleared=on_cleared,
        on_auth_error=on_auth_err,
    ) as wire:
        wire.start(transport="ws")  # Or transport="sse" for HTTP/1.1 proxies
        ready = await wire.wait_until_ready(timeout=5.0)
        print(f"Hydrated={ready} | Safe={wire.is_trading_safe()}")

        # Hot async execution loop — wire.is_trading_safe() is synchronous & O(1)
        for _ in range(5):
            if wire.is_trading_safe():
                # Route async order here
                pass
            await asyncio.sleep(1.0)


if __name__ == "__main__":
    asyncio.run(main())
```

### Pattern C: Firewall / Proxy Fallback with SSE (`transport="sse"`)

If your VPS or corporate network blocks WebSocket upgrades, switch a single parameter to use `https://wire.sovereigngrid.app/v1/stream`. Both transports share the exact same v1 event schema (`connection_established`, `state_snapshot`, `macro_event`, `cooldown_cleared`, `heartbeat`) and `15s` server heartbeats (default client watchdog: `sse_read_timeout=45.0`):

```python
wire.start(transport="sse")
```

### Pattern D: Lockout History & Shield Pause Audit

Runnable example: [`sdk/python/examples/lockouts_and_pause.py`](../sdk/python/examples/lockouts_and_pause.py)

```python
from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY") as wire:
    status = wire.get_status()
    lockouts = wire.get_lockouts(limit=10)
    print(
        f"status={status.status} safe={wire.is_trading_safe()} "
        f"paused={wire.is_paused} paused_until={wire.paused_until} "
        f"recent_lockouts={len(lockouts)}"
    )
    for entry in lockouts:
        print(f"  {entry.timestamp_utc} | bias={entry.directional_bias:+.2f} | {entry.headline}")
```

---

## 5. Safety & Resilience Semantics

Understanding how `WireStateTracker` evaluates `is_trading_safe()` prevents subtle surprises during restarts, network hiccups, or operator pauses.

### 5.1 `fail_mode="open"` vs. `fail_mode="closed"`

| Scenario | `fail_mode="open"` (SDK Default) | `fail_mode="closed"` (Strict Risk Mode) |
| :--- | :--- | :--- |
| **Startup before `state_snapshot` / `get_status()`** (`hydrated=False`) | `True` (allows entries) | `False` (blocks until hydrated) |
| **Connected + `GREEN_CLEAR`** | `True` | `True` |
| **Connected + active `RED_LOCKOUT`** (unpaused) | `False` (blocks) | `False` (blocks) |
| **Brief disconnect DURING active unexpired `RED_LOCKOUT`** | `False` (local monotonic timer keeps blocking until expiry!) | `False` (blocks) |
| **Disconnect while `GREEN_CLEAR`** (`connected=False`) | `True` (allows while reconnecting) | `False` (blocks until reconnected) |
| **Auth Revoked (`4003`) / Invalid Key (`4001`/`1008`)** | `True` (unless unexpired local lockout active) | `False` (blocks immediately) |
| **Connected + `shield_paused=True`** | `True` (soft bypass) | `True` (soft bypass) |
| **Disconnected or `4003` while `shield_paused=True`** | `True` | `False` (**still blocks!**) |

**Key implementation details:**
- **Monotonic Cooldown Timer:** `WireStateTracker` tracks active lockout expiry with `time.monotonic()`, so NTP clock adjustments never shorten or stretch a lockout. Once the timer hits `0`, `is_trading_safe()` transitions back to `True` automatically even if a `cooldown_cleared` frame was missed.
- **Instant Recovery:** When WIRE broadcasts `cooldown_cleared` (e.g., manual override or early clear), the SDK immediately resets `status` to `GREEN_CLEAR`, sets `cooldown_remaining_seconds` to `0`, and invokes `on_cooldown_cleared` + `on_state_changed`.
- **Recommendation:** Use `fail_mode="closed"` for live production capital where you never want to trade blind during an outage or after key revocation. Use `fail_mode="open"` for backtesting harnesses or strategies where uninterrupted execution takes priority over macro filtering.

### 5.2 `shield_paused` & `paused_until` Soft-Bypass Behavior

Operators can temporarily pause the circuit breaker from the **WIRE Shield Control Card** on `sovereigngrid.app` (for example, when intentionally trading through a scheduled FOMC or CPI release).

- **Metadata surfaced everywhere:** `shield_paused` (aliased as `is_paused`) and `paused_until` (nullable UTC ISO-8601 string, or `None` for an indefinite manual pause) are exposed on `WireClient` / `AsyncWireClient` properties, `WireState`, `MacroEvent`, and `CooldownCleared`. On `v3.1.0` servers that omit these fields, the SDK safely defaults them to `False` and `None`.
- **Connected soft bypass:** While your bot is connected and `shield_paused` is `True`, **`wire.is_trading_safe()` returns `True`** — keeping connected bots unblocked even if macro shocks fire (`trading_allowed: true` + `shield_paused: true`, or `v3.2.0+` `RED_LOCKOUT` + `shield_paused: true`), while still delivering `macro_event` telemetry so your logs and dashboards stay complete.
- **`fail_mode="closed"` safety invariant:** Soft bypass **never** overrides connectivity or credential failures. If a `fail_mode="closed"` client disconnects or receives `4003` (`auth_revoked`) while `shield_paused=True`, `is_trading_safe()` **still returns `False`**.

### 5.3 `get_lockouts(limit=10)` & Persistent `lockout_history` (`v3.2.0+`)

Use `wire.get_lockouts(limit=10)` (or `await wire.get_lockouts(limit=10)` in async code) to fetch recent macro circuit-breaker triggers as a `List[LogEntry]`.

Under the hood, the SDK calls:

```text
GET /v1/logs?status=RED_LOCKOUT&limit=<limit>
```

| Server Version | How `GET /v1/logs?status=RED_LOCKOUT&limit=10` Works | SDK Behavior |
| :--- | :--- | :--- |
| **WIRE `v3.2.0+`** | Queries the **persistent SQLite `lockout_history` table** directly (survives service restarts and returns `id`, `trigger_family`, and `source_domain` on each `LogEntry`) even after hundreds of routine `GREEN_SCORED` headlines. | Returns the server-filtered `List[LogEntry]` directly (validated through `_filter_lockouts`). |
| **WIRE `v3.1.0`** | Ignores the `status` query parameter and returns the latest `limit` mixed events from the general ring buffer. | Applies automatic **client-side fallback filtering** (`entry.status == "RED_LOCKOUT" or entry.shock_alert is True`, sliced to `limit`). |

> **Tip for `v3.1.0` servers:** If routine `GREEN_SCORED` headline volume is high and you want to scan deeper on a `v3.1.0` server, pass a larger window and slice locally (`wire.get_lockouts(limit=100)[:10]`). On `v3.2.0+`, `wire.get_lockouts(limit=10)` directly queries persistent SQLite `lockout_history`.

![Split view comparing the sovereigngrid.app WIRE Shield Control Card in PAUSED soft-bypass state with terminal output from lockouts_and_pause.py showing safe=True paused=True and recent RED_LOCKOUT history](../assets/py_4_paused_split_view.png)

*Figure 4 — Dashboard-to-SDK soft-bypass synchronization: toggling **Pause Shield** on the `sovereigngrid.app` Control Card keeps `wire.is_trading_safe() == True` (`paused=True`) with zero `4003` disconnects while `get_lockouts(limit=10)` returns persistent SQLite `lockout_history` rows.*

---

## 6. Troubleshooting & Error Code Reference

### Quick Diagnostic Matrix

| Error / Close Code | Transport & Wire Signal | SDK Exception / Callback | SDK Reconnect Behavior | Required Action |
| :--- | :--- | :--- | :--- | :--- |
| **`4003`** | WS close `4003`, WS/SSE `auth_revoked` frame, or REST/SSE HTTP `403` | `WireAuthError(code=4003)` -> `on_auth_error` | **Halts immediately** (never retries) | Key was revoked or prepaid pass expired. **Do NOT tight-loop reconnect.** Alert desk, issue a new key in `sovereigngrid.app`, update `WIRE_API_KEY`, and restart. |
| **`4009`** | WS close `4009`, WS `connection_limit_exceeded` frame, or SSE **HTTP `429`** + **`X-WIRE-Error-Code: 4009`** | `WireConnectionLimitError(code=4009)` -> `on_connection_limit` | **Halts by default** (`stop_on_connection_limit=True`) | Shared WS+SSE session cap exceeded (**Standard:** `1`, **Pro:** `3`, **Firm:** `5`). Close duplicate/zombie bots, share one client per process, or upgrade to Pro/Firm. |
| **`429`** (REST / Stream Rate Limit) | HTTP `429` with `Retry-After` (and `X-RateLimit-Limit`, `X-RateLimit-Remaining`, **no** `X-WIRE-Error-Code: 4009`) | `WireRateLimitError(code=429, retry_after=...)` | REST: raises by default; `retry_on_429=True` sleeps `Retry-After` and retries once. Streams: sleeps `Retry-After` before reconnecting. | Sliding-window REST cap exceeded (**Standard:** `60 req/min`, **Pro:** `180 req/min`, **Firm:** `300 req/min`). Stop polling `/v1/status` per tick — stream over WS/SSE and call O(1) `is_trading_safe()`. |
| **`4001` / `1008` / HTTP `401`** | WS close `4001` (or RFC 6455 `1008` on `v3.1.0`), WS `auth_error` frame, or REST/SSE HTTP `401` | `WireAuthError(code=4001\|1008\|401)` -> `on_auth_error` | **Halts immediately** (never retries) | Missing, malformed, or invalid API key — or forbidden query-string auth (`?api_key=`). Check `WIRE_API_KEY` for typos or trailing newlines. |

### Detailed Guidance for Common Issues

#### 1. `4003` — Revoked or Expired Key (Instant Disconnect)
When a key is revoked or a pass expires, WIRE immediately terminates active WebSocket and SSE streams with code `4003` and rejects REST calls with HTTP `403`.
- **Never** wrap `wire.run_ws()` or `wire.start()` inside an outer `while True:` retry loop without checking `isinstance(wire.last_error, WireAuthError)`. Tight-loop reconnecting on `4003` wastes CPU and triggers abuse rate limits.
- Register `on_auth_error` to notify Slack/PagerDuty/email immediately and halt new entries cleanly.

#### 2. `4009` — Concurrent WS + SSE Limit Exceeded
Standard keys allow **`1`** active stream total, Pro keys allow **`3`** active streams total, and Firm keys allow **`5`** active streams total (shared across `/v1/ws` and `/v1/stream`).
- On SSE (`/v1/stream`), a `4009` cap rejection arrives as **HTTP `429`** accompanied by header **`X-WIRE-Error-Code: 4009`**. The Python SDK inspects `X-WIRE-Error-Code` automatically and dispatches `WireConnectionLimitError` (not `WireRateLimitError`).
- Always call `wire.close()` / `await wire.aclose()` (or use `with` / `async with`) so exited processes immediately free their slot.
- If you run multiple strategies in Python, instantiate **one** `WireClient` at process startup and pass it into every strategy object (`wire.is_trading_safe()` is lock-protected and thread-safe).

#### 3. `429` — REST Rate Limit & `Retry-After`
If you hit `60 req/min` (Standard) or `180 req/min` (Pro) on REST calls (`get_status`, `get_logs`, `get_lockouts`):

```python
from wire_client import WireClient, WireRateLimitError

with WireClient("wire_live_YOUR_API_KEY") as wire:
    # Option 1: Let the SDK automatically sleep Retry-After and retry once
    state = wire.get_status(retry_on_429=True)

    # Option 2: Handle WireRateLimitError explicitly
    try:
        lockouts = wire.get_lockouts(limit=10)
    except WireRateLimitError as err:
        print(f"Rate limited ({err.remaining}/{err.limit}); retry in {err.retry_after}s")
```

#### 4. Header-Only Authentication (Never Use `?api_key=`)
WIRE enforces **strict header-only authentication** on all REST (`/v1/status`, `/v1/logs`) and SSE (`/v1/stream`) endpoints — and strongly recommends headers on `/v1/ws` so secrets never leak into proxy logs or browser histories:
- **Default (`auth_header="bearer"`):** sends `Authorization: Bearer wire_live_YOUR_API_KEY`
- **Alternative (`auth_header="x-api-key"`):** sends `X-API-Key: wire_live_YOUR_API_KEY`
- Passing `?api_key=...` on REST or SSE returns **HTTP `401`**, and passing query parameters in `ws_url` or `sse_url` raises `ValueError` inside the Python SDK immediately.

#### 5. Local / Staging Server Overrides
To point the SDK at a local or staging WIRE instance without modifying code, pass `base_url` (which automatically derives `ws_url` and `sse_url`):

```python
wire = WireClient(
    "wire_live_YOUR_API_KEY",
    base_url="http://127.0.0.1:8000",  # derives ws://127.0.0.1:8000/v1/ws & http://127.0.0.1:8000/v1/stream
    fail_mode="closed",
)
```

![Stacked terminal verification showing single-shot WIRE FATAL AUTH 4003 clean halt under fail_mode='closed' and 18/18 passing pytest cases in test_wire_client.py](../assets/py_5_4003_and_pytest.png)

*Figure 5 — Instant `4003` revocation halt proof (`[WIRE FATAL AUTH 4003]` with zero reconnect spam and `is_trading_safe() == False` under `fail_mode="closed"`) alongside `18/18` passing unit tests in `sdk/python/tests/test_wire_client.py`.*

---

## 7. Related Guides & Reference Specs

- **Python SDK Reference:** [`sdk/python/README.md`](../sdk/python/README.md) & [`sdk/python/wire_client.py`](../sdk/python/wire_client.py)
- **Runnable Python Examples:**
  - [`sdk/python/examples/sync_entry_gate.py`](../sdk/python/examples/sync_entry_gate.py)
  - [`sdk/python/examples/async_stream.py`](../sdk/python/examples/async_stream.py)
  - [`sdk/python/examples/lockouts_and_pause.py`](../sdk/python/examples/lockouts_and_pause.py)
- **OpenAPI 3.1.0 Specification:** [`sdk/cloud/openapi_v1.yaml`](../sdk/cloud/openapi_v1.yaml)
- **Sibling Integration Guides:**
  - [NinjaTrader 8 & C# Integration Guide](./NINJATRADER8_CSHARP_GUIDE.md)
  - [Cloud & No-Code Webhook Gate Guide (Cloudflare Workers, AWS Lambda, n8n, Make.com)](./CLOUD_NOCODE_GUIDE.md)
