"""
Offline unit test suite for WIRE — Macro Sentiment Shield & Circuit-Breaker API Python SDK.

Zero live network calls; exercises:
- Default/custom endpoints and strict header-only authentication
- state_snapshot immediate hydration after connection_established
- macro_event shock lockout and cooldown_cleared immediate recovery
- fail_mode="open" | "closed" and local monotonic cooldown auto-expiry
- 4009 concurrency cap (WS frame, WS close, SSE HTTP 429 + X-WIRE-Error-Code: 4009)
- 4003 / 4001 / 401 / 403 fatal auth handling (stops reconnects & invokes callback)
- HTTP 429 with Retry-After handling (REST sync/async + SSE stream pacing)
- shield_paused / is_paused / paused_until metadata & soft bypass across all payloads
- get_lockouts(limit=10) sync + async with v3.1.0 client-side fallback
"""

from __future__ import annotations

import asyncio
import json
import sys
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch

import httpx
import pytest

SDK_DIR = Path(__file__).resolve().parent.parent
if str(SDK_DIR) not in sys.path:
    sys.path.insert(0, str(SDK_DIR))

import wire_client as wc  # noqa: E402
from wire_client import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_SSE_URL,
    DEFAULT_WS_URL,
    AsyncWireClient,
    ConnectionInfo,
    CooldownCleared,
    LogEntry,
    LogsResponse,
    MacroEvent,
    WireAuthError,
    WireClient,
    WireConnectionLimitError,
    WireRateLimitError,
    WireState,
    WireStateTracker,
    __version__,
    _compute_backoff,
    _parse_http_error,
)

TEST_KEY = "wire_live_YOUR_API_KEY"


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _sample_status_payload(**overrides: Any) -> Dict[str, Any]:
    base: Dict[str, Any] = {
        "api_version": "v1",
        "server": "WIRE/3.2.0",
        "timestamp": "2026-12-06T04:00:00Z",
        "trading_allowed": True,
        "status": "GREEN_CLEAR",
        "shock_alert": False,
        "cooldown_remaining_seconds": 0,
        "directional_bias": 0.14,
        "last_headline": "Markets steady ahead of CPI release",
        "matched_triggers": [],
        "last_updated_utc": "2026-12-06T04:00:00Z",
        "last_updated_ny": "2026-12-05 23:00:00 EST",
        "subscriber": "desk_alpha",
        "plan": "pro",
    }
    base.update(overrides)
    return base


def _sample_logs_payload(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "api_version": "v1",
        "server": "WIRE/3.2.0",
        "timestamp": "2026-12-06T04:00:00Z",
        "total_logged_events": len(events),
        "returned_count": len(events),
        "events": events,
        "logs": [e.get("raw", e.get("headline", "")) for e in events],
    }


# ------------------------------------------------------------------------------
# 1. Defaults, URL Config, Strict Header-Only Auth, & Package Metadata
# ------------------------------------------------------------------------------
def test_default_endpoints_and_custom_overrides() -> None:
    assert DEFAULT_BASE_URL == "https://wire.sovereigngrid.app"
    assert DEFAULT_WS_URL == "wss://wire.sovereigngrid.app/v1/ws"
    assert DEFAULT_SSE_URL == "https://wire.sovereigngrid.app/v1/stream"

    with WireClient(TEST_KEY) as client:
        assert client.base_url == "https://wire.sovereigngrid.app"
        assert client.ws_url == "wss://wire.sovereigngrid.app/v1/ws"
        assert client.sse_url == "https://wire.sovereigngrid.app/v1/stream"
        assert TEST_KEY not in repr(client)

    async_client = AsyncWireClient(
        TEST_KEY,
        base_url="http://127.0.0.1:8000/",
        ws_url="ws://127.0.0.1:8000/v1/ws",
        sse_url="http://127.0.0.1:8000/v1/stream",
    )
    assert async_client.base_url == "http://127.0.0.1:8000"
    assert async_client.ws_url == "ws://127.0.0.1:8000/v1/ws"
    assert async_client.sse_url == "http://127.0.0.1:8000/v1/stream"
    assert TEST_KEY not in repr(async_client)

    # Passing wss://.../v1/ws as base_url normalizes cleanly for REST
    ws_base_client = AsyncWireClient(TEST_KEY, base_url="wss://wire.sovereigngrid.app/v1/ws")
    assert ws_base_client.base_url == "https://wire.sovereigngrid.app"
    assert ws_base_client.ws_url == "wss://wire.sovereigngrid.app/v1/ws"


def test_strict_header_only_auth_modes_and_validation() -> None:
    captured_requests: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json=_sample_status_payload())

    # Bearer header (default)
    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as client:
        client._http = httpx.Client(
            base_url=client.base_url,
            headers=client._headers,
            transport=httpx.MockTransport(handler),
        )
        st = client.get_status()
        assert st.status == "GREEN_CLEAR"

    # X-API-Key header
    with WireClient(
        TEST_KEY, base_url="https://wire.sovereigngrid.app", auth_header="x-api-key"
    ) as client:
        client._http = httpx.Client(
            base_url=client.base_url,
            headers=client._headers,
            transport=httpx.MockTransport(handler),
        )
        client.get_status()

    assert len(captured_requests) == 2
    assert captured_requests[0].headers["Authorization"] == f"Bearer {TEST_KEY}"
    assert "api_key" not in str(captured_requests[0].url)
    assert TEST_KEY not in str(captured_requests[0].url)

    assert captured_requests[1].headers["X-API-Key"] == TEST_KEY
    assert "api_key" not in str(captured_requests[1].url)
    assert TEST_KEY not in str(captured_requests[1].url)

    with pytest.raises(ValueError):
        WireClient("")
    with pytest.raises(ValueError):
        WireClient(TEST_KEY, auth_header="query")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        WireClient(TEST_KEY, ws_url="wss://wire.sovereigngrid.app/v1/ws?api_key=bad")


def test_pyproject_metadata_and_exports() -> None:
    pyproject_path = SDK_DIR / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    assert data["project"]["name"] == "wire-sdk"
    assert data["project"]["version"] == "3.2.0"
    assert data["project"]["version"] == __version__
    assert "WIRE — Macro Sentiment Shield & Circuit-Breaker API" in data["project"]["description"]
    assert data["project"]["urls"]["Repository"] == "https://github.com/SovereignGrid/Wire_Macro-sentiment-shield"
    assert "httpx" in " ".join(data["project"]["dependencies"])
    assert "websockets" in " ".join(data["project"]["dependencies"])


def test_backoff_with_jitter_bounds() -> None:
    for attempt in range(1, 8):
        delay = _compute_backoff(attempt, base_delay=1.0, max_delay=30.0, jitter_ratio=0.25)
        expected_min = min(30.0, 1.0 * (2.0 ** (attempt - 1)))
        assert expected_min <= delay <= 30.0


# ------------------------------------------------------------------------------
# 2. fail_mode="open" | "closed", state_snapshot Hydration & Cooldown Auto-Expiry
# ------------------------------------------------------------------------------
def test_fail_mode_open_and_closed_policies() -> None:
    open_tracker = WireStateTracker(fail_mode="open")
    closed_tracker = WireStateTracker(fail_mode="closed")

    # Before connection & hydration
    assert open_tracker.is_trading_safe() is True
    assert closed_tracker.is_trading_safe() is False

    # Hydrating RED_LOCKOUT blocks BOTH open and closed
    red_snapshot = _sample_status_payload(
        type="state_snapshot",
        trading_allowed=False,
        status="RED_LOCKOUT",
        shock_alert=True,
        cooldown_remaining_seconds=180,
        directional_bias=-0.85,
        last_headline="Emergency 50bps Fed cut",
        matched_triggers=["emergency", "fed"],
    )
    open_tracker.set_connected(True)
    closed_tracker.set_connected(True)
    st_open, changed_open = open_tracker.apply_state_snapshot(red_snapshot)
    st_closed, changed_closed = closed_tracker.apply_state_snapshot(red_snapshot)

    assert open_tracker.is_trading_safe() is False
    assert closed_tracker.is_trading_safe() is False
    assert st_open.status == "RED_LOCKOUT"
    assert st_open.cooldown_remaining_seconds > 170
    assert changed_open is True
    assert st_closed.status == "RED_LOCKOUT"
    assert changed_closed is False  # closed was already False

    # Hydrating GREEN_CLEAR while connected allows trading in both modes
    green_snapshot = _sample_status_payload(type="state_snapshot")
    open_tracker.apply_state_snapshot(green_snapshot)
    closed_tracker.apply_state_snapshot(green_snapshot)
    assert open_tracker.is_trading_safe() is True
    assert closed_tracker.is_trading_safe() is True

    # Disconnecting honors fail_mode
    open_tracker.set_connected(False)
    closed_tracker.set_connected(False)
    assert open_tracker.is_trading_safe() is True
    assert closed_tracker.is_trading_safe() is False

    with pytest.raises(ValueError):
        WireStateTracker(fail_mode="invalid")  # type: ignore[arg-type]


def test_local_monotonic_cooldown_expiry() -> None:
    tracker = WireStateTracker(fail_mode="closed")
    tracker.set_connected(True)
    tracker.apply_state_snapshot(
        _sample_status_payload(
            trading_allowed=False,
            status="RED_LOCKOUT",
            shock_alert=True,
            cooldown_remaining_seconds=5,
        )
    )
    assert tracker.is_trading_safe() is False

    # Simulate expiry without sleeping by nudging internal monotonic deadline
    tracker._cooldown_expiry_mono = tracker._cooldown_expiry_mono - 10.0
    assert tracker.is_trading_safe() is True
    state = tracker.get_state()
    assert state.status == "GREEN_CLEAR"
    assert state.cooldown_remaining_seconds == 0


# ------------------------------------------------------------------------------
# 3. connection_established -> state_snapshot -> macro_event -> cooldown_cleared
# ------------------------------------------------------------------------------
def test_ws_frame_lifecycle_and_cooldown_cleared() -> None:
    connected_events: List[ConnectionInfo] = []
    state_events: List[WireState] = []
    macro_events: List[MacroEvent] = []
    shock_events: List[MacroEvent] = []
    cleared_events: List[CooldownCleared] = []

    async def scenario() -> None:
        client = AsyncWireClient(
            TEST_KEY,
            base_url="http://127.0.0.1:8000",
            fail_mode="closed",
            on_connected=connected_events.append,
            on_state_changed=state_events.append,
            on_macro_event=macro_events.append,
            on_shock_alert=shock_events.append,
            on_cooldown_cleared=cleared_events.append,
        )

        # 1. connection_established
        await client._handle_wire_frame(
            {
                "type": "connection_established",
                "api_version": "v1",
                "server": "WIRE/3.2.0",
                "transport": "ws",
                "subscriber": "desk_alpha",
                "plan": "pro",
                "max_ws_connections": 5,
                "max_connections": 5,
                "active_connections": 1,
                "timestamp": "2026-12-06T04:00:00Z",
            }
        )
        assert client.is_connected is True
        assert len(connected_events) == 1
        assert connected_events[0].max_connections == 5

        # 2. Immediate state_snapshot hydration (GREEN_CLEAR)
        await client._handle_wire_frame(
            _sample_status_payload(type="state_snapshot", trading_allowed=True, status="GREEN_CLEAR")
        )
        assert await client.wait_until_ready(timeout=0.5) is True
        assert client.is_trading_safe() is True

        # 3. Live macro_event triggers RED_LOCKOUT
        await client._handle_wire_frame(
            {
                "type": "macro_event",
                "api_version": "v1",
                "server": "WIRE/3.2.0",
                "timestamp": "2026-12-06T04:01:00Z",
                "timestamp_ny": "2026-12-05 23:01:00 EST",
                "headline": "Unexpected CPI spike triggers circuit breaker",
                "directional_bias": -0.92,
                "shock_alert": True,
                "trading_allowed": False,
                "status": "RED_LOCKOUT",
                "cooldown_seconds": 300,
                "cooldown_remaining_seconds": 300,
                "matched_triggers": ["cpi", "shock"],
                "source": "rss://wire-test",
            }
        )
        assert client.is_trading_safe() is False
        assert client.get_cached_state().status == "RED_LOCKOUT"
        assert len(macro_events) == 1
        assert len(shock_events) == 1

        # 4. cooldown_cleared immediately restores safe trading & fires callback
        await client._handle_wire_frame(
            {
                "type": "cooldown_cleared",
                "api_version": "v1",
                "server": "WIRE/3.2.0",
                "timestamp": "2026-12-06T04:01:10Z",
                "timestamp_ny": "2026-12-05 23:01:10 EST",
                "trading_allowed": True,
                "status": "GREEN_CLEAR",
                "shock_alert": False,
                "cooldown_remaining_seconds": 0,
                "reason": "admin_override",
                "cleared_by": "admin",
            }
        )
        assert client.is_trading_safe() is True
        st = client.get_cached_state()
        assert st.status == "GREEN_CLEAR"
        assert st.cooldown_remaining_seconds == 0
        assert len(cleared_events) == 1
        assert cleared_events[0].reason == "admin_override"
        assert len(state_events) == 3  # snapshot -> lockout -> cleared
        await client.aclose()

    _run(scenario())


# ------------------------------------------------------------------------------
# 4. 4003 Auth Revoked / Expired & 4009 Connection Limit Exceeded
# ------------------------------------------------------------------------------
def test_4003_auth_revoked_stops_ws_reconnect_and_invokes_callback() -> None:
    auth_errors: List[WireAuthError] = []
    connect_attempts = 0

    class FakeWS4003:
        def __init__(self) -> None:
            self._messages = [
                json.dumps(
                    {
                        "type": "auth_revoked",
                        "code": 4003,
                        "message": "API key revoked",
                    }
                )
            ]

        async def __aenter__(self) -> "FakeWS4003":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def recv(self) -> str:
            return self._messages.pop(0)

        async def send(self, _msg: str) -> None:
            return None

        async def close(self, **_kwargs: Any) -> None:
            return None

    def fake_ws_connect(_url: str, **_kwargs: Any) -> FakeWS4003:
        nonlocal connect_attempts
        connect_attempts += 1
        return FakeWS4003()

    async def scenario() -> None:
        client = AsyncWireClient(
            TEST_KEY,
            base_url="http://127.0.0.1:8000",
            fail_mode="closed",
            reconnect_base_delay=0.1,
            on_auth_error=auth_errors.append,
        )
        with patch.object(wc, "_ws_connect", side_effect=fake_ws_connect):
            await client.run_ws()

        assert connect_attempts == 1  # Stopped immediately; zero reconnect loop
        assert len(auth_errors) == 1
        assert auth_errors[0].code == 4003
        assert isinstance(client.last_error, WireAuthError)
        assert client.is_trading_safe() is False
        await client.aclose()

    _run(scenario())


def test_ws_close_code_4003_and_4009_handling() -> None:
    from types import SimpleNamespace

    class FakeCloseExc(wc.ConnectionClosed):  # type: ignore[misc]
        def __init__(self, code: int, reason: str) -> None:
            Exception.__init__(self, reason)
            self.rcvd = SimpleNamespace(code=code, reason=reason)
            self.sent = None

    async def run_with_close(code: int, reason: str) -> tuple[int, List[WireAuthError], List[WireConnectionLimitError]]:
        attempts = 0
        auth_errs: List[WireAuthError] = []
        cap_errs: List[WireConnectionLimitError] = []

        class FailingWS:
            async def __aenter__(self) -> "FailingWS":
                raise FakeCloseExc(code, reason)

            async def __aexit__(self, *args: Any) -> None:
                return None

        def fake_connect(_url: str, **_kwargs: Any) -> FailingWS:
            nonlocal attempts
            attempts += 1
            return FailingWS()

        client = AsyncWireClient(
            TEST_KEY,
            base_url="http://127.0.0.1:8000",
            stop_on_connection_limit=True,
            on_auth_error=auth_errs.append,
            on_connection_limit=cap_errs.append,
        )
        with patch.object(wc, "_ws_connect", side_effect=fake_connect):
            await asyncio.wait_for(client.run_ws(), timeout=2.0)
        await client.aclose()
        return attempts, auth_errs, cap_errs

    attempts_4003, auth_errs_4003, _ = _run(run_with_close(4003, "Key expired"))
    assert attempts_4003 == 1
    assert len(auth_errs_4003) == 1
    assert auth_errs_4003[0].code == 4003

    attempts_4009, _, cap_errs_4009 = _run(run_with_close(4009, "Concurrency cap hit"))
    assert attempts_4009 == 1
    assert len(cap_errs_4009) == 1
    assert cap_errs_4009[0].code == 4009


def test_4009_frame_and_sse_http_429_differentiation() -> None:
    # SSE 429 with X-WIRE-Error-Code: 4009 -> WireConnectionLimitError
    sse_cap_resp = httpx.Response(
        429,
        headers={"X-WIRE-Error-Code": "4009"},
        json={"detail": "Concurrent connection limit reached (2 max)."},
    )
    err_cap = _parse_http_error(sse_cap_resp)
    assert isinstance(err_cap, WireConnectionLimitError)
    assert err_cap.code == 4009

    # REST/SSE 429 without 4009 -> WireRateLimitError with Retry-After
    rest_rl_resp = httpx.Response(
        429,
        headers={
            "Retry-After": "19",
            "X-RateLimit-Limit": "60",
            "X-RateLimit-Remaining": "0",
        },
        json={"detail": "Rate limit exceeded (60 req/min)."},
    )
    err_rl = _parse_http_error(rest_rl_resp)
    assert isinstance(err_rl, WireRateLimitError)
    assert err_rl.code == 429
    assert err_rl.retry_after == 19
    assert err_rl.limit == 60
    assert err_rl.remaining == 0

    # 4009 WS frame
    cap_events: List[WireConnectionLimitError] = []

    async def frame_scenario() -> None:
        client = AsyncWireClient(
            TEST_KEY,
            base_url="http://127.0.0.1:8000",
            stop_on_connection_limit=True,
            on_connection_limit=cap_events.append,
        )
        directive = await client._handle_wire_frame(
            {
                "type": "connection_limit_exceeded",
                "code": 4009,
                "plan": "standard",
                "max_connections": 2,
                "active_connections": 2,
                "message": "Concurrent connection limit reached (2 max).",
            }
        )
        assert directive == "stop_cap"
        assert len(cap_events) == 1
        assert cap_events[0].code == 4009
        assert cap_events[0].plan == "standard"
        assert cap_events[0].max_connections == 2
        await client.aclose()

    _run(frame_scenario())


# ------------------------------------------------------------------------------
# 5. HTTP 429 Retry-After Handling (Sync + Async REST) & 403 Auth Error on REST
# ------------------------------------------------------------------------------
def test_http_429_retry_after_sync_and_async() -> None:
    calls = 0

    def flaky_429_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "7", "X-RateLimit-Limit": "60"},
                json={"detail": "Rate limit exceeded."},
            )
        return httpx.Response(200, json=_sample_status_payload())

    # Sync: retry_on_429=False raises WireRateLimitError immediately
    calls = 0
    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as client:
        client._http = httpx.Client(
            base_url=client.base_url,
            headers=client._headers,
            transport=httpx.MockTransport(flaky_429_handler),
        )
        with pytest.raises(WireRateLimitError) as exc_info:
            client.get_status(retry_on_429=False)
        assert exc_info.value.retry_after == 7
        assert exc_info.value.limit == 60

    # Sync: retry_on_429=True sleeps Retry-After and succeeds
    calls = 0
    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as client:
        client._http = httpx.Client(
            base_url=client.base_url,
            headers=client._headers,
            transport=httpx.MockTransport(flaky_429_handler),
        )
        with patch.object(wc.time, "sleep") as mock_sleep:
            state = client.get_status(retry_on_429=True)
        mock_sleep.assert_called_once_with(7)
        assert state.status == "GREEN_CLEAR"
        assert calls == 2

    # Async: retry_on_429=True awaits Retry-After and succeeds
    async def async_scenario() -> None:
        nonlocal calls
        calls = 0
        async with AsyncWireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as client:
            client._http = httpx.AsyncClient(
                base_url=client.base_url,
                headers=client._headers,
                transport=httpx.MockTransport(flaky_429_handler),
            )
            with patch.object(wc.asyncio, "sleep", new_callable=AsyncMock) as mock_asleep:
                state = await client.get_status(retry_on_429=True)
            mock_asleep.assert_awaited_once_with(7)
            assert state.status == "GREEN_CLEAR"
            assert calls == 2

    _run(async_scenario())


# ------------------------------------------------------------------------------
# 8. v3.2.0 LogEntry Fields & Clean Sync SSE Teardown (Zero Pending Tasks)
# ------------------------------------------------------------------------------
def test_log_entry_v320_lockout_history_fields() -> None:
    entry = LogEntry.from_dict(
        {
            "id": 42,
            "timestamp_utc": "2026-12-13T05:00:00Z",
            "timestamp_ny": "2026-12-13 00:00:00 EST",
            "status": "RED_LOCKOUT",
            "shock_alert": True,
            "trigger_family": "US_CPI",
            "cooldown_seconds": 600,
            "directional_bias": -0.78,
            "headline": "US CPI +0.5% vs +0.3% expected",
            "matched_triggers": ["cpi"],
            "source": "rss",
            "source_domain": "bls.gov",
            "raw": "[RED_LOCKOUT] US CPI +0.5%",
        }
    )
    assert entry.id == 42
    assert entry.trigger_family == "US_CPI"
    assert entry.source_domain == "bls.gov"
    assert entry.cooldown_seconds == 600

    # Backward compatibility when optional v3.2.0 fields are omitted
    legacy = LogEntry.from_dict({"status": "GREEN_SCORED", "headline": "Quiet session", "raw": "ok"})
    assert legacy.id is None
    assert legacy.trigger_family is None
    assert legacy.source_domain is None


def test_sync_sse_stop_tears_down_cleanly_without_pending_task_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time as _time

    class _FakeIdleSseResponse:
        status_code = 200
        headers: Dict[str, str] = {"content-type": "text/event-stream"}

        async def __aenter__(self) -> "_FakeIdleSseResponse":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        async def aiter_lines(self):
            yield "event: connection_established"
            yield 'data: {"type":"connection_established","api_version":"v1","server":"WIRE/3.2.0","transport":"sse","subscriber":"desk","plan":"pro","max_connections":5,"active_connections":1,"timestamp":"2026-12-13T05:00:00Z"}'
            yield ""
            yield "event: state_snapshot"
            yield 'data: {"type":"state_snapshot","api_version":"v1","server":"WIRE/3.2.0","timestamp":"2026-12-13T05:00:00Z","trading_allowed":true,"status":"GREEN_CLEAR","shock_alert":false,"cooldown_remaining_seconds":0,"directional_bias":0.0,"last_headline":"Quiet","matched_triggers":[],"last_updated_utc":"2026-12-13T05:00:00Z","last_updated_ny":"2026-12-13 00:00:00 EST","shield_paused":false,"paused_until":null}'
            yield ""
            await asyncio.sleep(60.0)

    class _FakeSseClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "_FakeSseClient":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        def stream(
            self, method: str, url: str, headers: Optional[Dict[str, str]] = None
        ) -> _FakeIdleSseResponse:
            return _FakeIdleSseResponse()

    monkeypatch.setattr(wc.httpx, "AsyncClient", _FakeSseClient)

    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as wire:
        wire.start(transport="sse")
        assert wire.wait_until_ready(timeout=5.0) is True
        assert wire.is_trading_safe() is True

        t0 = _time.monotonic()
        wire.stop(timeout=5.0)
        elapsed = _time.monotonic() - t0
        assert elapsed < 1.5
        assert wire.is_connected is False


def test_rest_403_triggers_auth_error_callback() -> None:
    auth_errors: List[WireAuthError] = []

    def revoked_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "API key revoked."})

    with WireClient(
        TEST_KEY,
        base_url="https://wire.sovereigngrid.app",
        fail_mode="closed",
        on_auth_error=auth_errors.append,
    ) as client:
        client._http = httpx.Client(
            base_url=client.base_url,
            headers=client._headers,
            transport=httpx.MockTransport(revoked_handler),
        )
        with pytest.raises(WireAuthError) as exc_info:
            client.get_status()
        assert exc_info.value.code == 4003
        assert len(auth_errors) == 1
        assert client.last_error is exc_info.value
        assert client.is_trading_safe() is False


# ------------------------------------------------------------------------------
# 6. shield_paused / is_paused / paused_until Metadata & Soft Bypass
# ------------------------------------------------------------------------------
def test_shield_paused_defaults_when_omitted_v310() -> None:
    st = WireState.from_dict(_sample_status_payload())
    assert st.shield_paused is False
    assert st.is_paused is False
    assert st.paused_until is None

    ev = MacroEvent.from_dict(
        {
            "timestamp": "2026-12-06T04:00:00Z",
            "timestamp_ny": "2026-12-05 23:00:00 EST",
            "headline": "Routine headline",
            "directional_bias": 0.05,
            "shock_alert": False,
            "trading_allowed": True,
            "status": "GREEN_CLEAR",
            "cooldown_seconds": 0,
            "cooldown_remaining_seconds": 0,
            "matched_triggers": [],
            "source": "rss",
        }
    )
    assert ev.shield_paused is False
    assert ev.is_paused is False
    assert ev.paused_until is None

    cl = CooldownCleared.from_dict(
        {
            "timestamp": "2026-12-06T04:00:00Z",
            "timestamp_ny": "2026-12-05 23:00:00 EST",
        }
    )
    assert cl.shield_paused is False
    assert cl.is_paused is False
    assert cl.paused_until is None


def test_shield_paused_soft_bypass_across_all_surfaces() -> None:
    paused_until = "2026-12-06T06:00:00Z"

    # 1. REST /v1/status on sync WireClient
    def paused_status_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_sample_status_payload(
                trading_allowed=True,
                status="GREEN_CLEAR",
                shield_paused=True,
                paused_until=paused_until,
            ),
        )

    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app", fail_mode="open") as wire:
        wire._http = httpx.Client(
            base_url=wire.base_url,
            headers=wire._headers,
            transport=httpx.MockTransport(paused_status_handler),
        )
        st = wire.get_status()
        assert st.trading_allowed is True
        assert st.shield_paused is True
        assert st.is_paused is True
        assert st.paused_until == paused_until
        assert wire.shield_paused is True
        assert wire.is_paused is True
        assert wire.paused_until == paused_until
        assert wire.is_trading_safe() is True

    # 2. Streaming state_snapshot, macro_event (soft bypass!), and cooldown_cleared on AsyncWireClient
    async def streaming_scenario() -> None:
        captured_macro: List[MacroEvent] = []
        captured_cleared: List[CooldownCleared] = []
        captured_states: List[WireState] = []

        async with AsyncWireClient(
            TEST_KEY,
            base_url="http://127.0.0.1:8000",
            fail_mode="closed",
            on_macro_event=captured_macro.append,
            on_cooldown_cleared=captured_cleared.append,
            on_state_changed=captured_states.append,
        ) as wire:
            await wire._handle_wire_frame(
                {
                    "type": "connection_established",
                    "transport": "ws",
                    "subscriber": "desk_alpha",
                    "plan": "pro",
                    "max_connections": 5,
                    "active_connections": 1,
                    "timestamp": "2026-12-06T04:00:00Z",
                }
            )
            # state_snapshot with shield_paused=True & trading_allowed=True
            await wire._handle_wire_frame(
                _sample_status_payload(
                    type="state_snapshot",
                    trading_allowed=True,
                    status="GREEN_CLEAR",
                    shield_paused=True,
                    paused_until=paused_until,
                )
            )
            assert wire.is_trading_safe() is True
            assert wire.is_paused is True
            assert wire.shield_paused is True
            assert wire.paused_until == paused_until
            cached = wire.get_cached_state()
            assert cached.is_paused is True
            assert cached.shield_paused is True
            assert cached.paused_until == paused_until

            # macro_event during soft bypass: shock_alert=True but trading_allowed=True + shield_paused=True
            await wire._handle_wire_frame(
                {
                    "type": "macro_event",
                    "timestamp": "2026-12-06T04:05:00Z",
                    "timestamp_ny": "2026-12-05 23:05:00 EST",
                    "headline": "CPI print during maintenance soft bypass",
                    "directional_bias": -0.88,
                    "shock_alert": True,
                    "trading_allowed": True,
                    "status": "GREEN_CLEAR",
                    "cooldown_seconds": 300,
                    "cooldown_remaining_seconds": 0,
                    "matched_triggers": ["cpi"],
                    "source": "rss://test",
                    "shield_paused": True,
                    "paused_until": paused_until,
                }
            )
            assert wire.is_trading_safe() is True  # Soft bypass keeps trading safe!
            assert wire.is_paused is True
            assert wire.shield_paused is True
            assert captured_macro[0].shield_paused is True
            assert captured_macro[0].is_paused is True
            assert captured_macro[0].paused_until == paused_until

            # cooldown_cleared ends pause window
            await wire._handle_wire_frame(
                {
                    "type": "cooldown_cleared",
                    "timestamp": "2026-12-06T04:10:00Z",
                    "timestamp_ny": "2026-12-05 23:10:00 EST",
                    "trading_allowed": True,
                    "status": "GREEN_CLEAR",
                    "shock_alert": False,
                    "cooldown_remaining_seconds": 0,
                    "reason": "shield_resumed",
                    "cleared_by": "admin",
                    "shield_paused": False,
                    "paused_until": None,
                }
            )
            assert captured_cleared[0].shield_paused is False
            assert captured_cleared[0].is_paused is False
            assert captured_cleared[0].paused_until is None
            assert wire.is_paused is False
            assert wire.shield_paused is False
            assert wire.paused_until is None
            assert wire.is_trading_safe() is True
            assert len(captured_states) >= 2  # state_snapshot + pause->unpaused transition

    _run(streaming_scenario())


def test_shield_paused_bypasses_red_lockout_and_honors_fail_closed_on_disconnect_or_4003() -> None:
    paused_until = "2026-12-06T07:00:00Z"

    async def scenario() -> None:
        auth_errors: List[WireAuthError] = []
        async with AsyncWireClient(
            TEST_KEY,
            base_url="http://127.0.0.1:8000",
            fail_mode="closed",
            on_auth_error=auth_errors.append,
        ) as wire:
            await wire._handle_wire_frame(
                {
                    "type": "connection_established",
                    "transport": "ws",
                    "subscriber": "desk_alpha",
                    "plan": "pro",
                    "max_connections": 5,
                    "active_connections": 1,
                    "timestamp": "2026-12-06T04:00:00Z",
                }
            )
            # v3.2.0-style RED_LOCKOUT snapshot with shield_paused=True -> bypasses lockout
            await wire._handle_wire_frame(
                _sample_status_payload(
                    type="state_snapshot",
                    trading_allowed=False,
                    status="RED_LOCKOUT",
                    shock_alert=True,
                    cooldown_remaining_seconds=180,
                    shield_paused=True,
                    paused_until=paused_until,
                )
            )
            assert wire.is_paused is True
            assert wire.shield_paused is True
            assert wire.paused_until == paused_until
            assert wire.is_trading_safe() is True

            # macro_event with trading_allowed=False + shield_paused=True -> still bypasses
            await wire._handle_wire_frame(
                {
                    "type": "macro_event",
                    "timestamp": "2026-12-06T04:01:00Z",
                    "timestamp_ny": "2026-12-05 23:01:00 EST",
                    "headline": "Emergency rate shock while shield paused",
                    "directional_bias": -0.95,
                    "shock_alert": True,
                    "trading_allowed": False,
                    "status": "RED_LOCKOUT",
                    "cooldown_seconds": 300,
                    "cooldown_remaining_seconds": 300,
                    "matched_triggers": ["emergency"],
                    "source": "rss://test",
                    "shield_paused": True,
                    "paused_until": paused_until,
                }
            )
            assert wire.is_paused is True
            assert wire.is_trading_safe() is True

            # Disconnecting with fail_mode="closed" MUST block even while shield_paused=True
            wire.state.set_connected(False)
            assert wire.is_trading_safe() is False

            # Reconnecting restores paused bypass
            wire.state.set_connected(True)
            assert wire.is_trading_safe() is True

            # Fatal 4003 auth_revoked with fail_mode="closed" MUST block even while shield_paused=True
            directive = await wire._handle_wire_frame(
                {"type": "auth_revoked", "code": 4003, "message": "Key revoked"}
            )
            assert directive == "stop_auth"
            assert len(auth_errors) == 1
            assert wire.is_trading_safe() is False

        # Verify fail_mode="open" allows on disconnect while paused
        open_tracker = WireStateTracker(fail_mode="open")
        open_tracker.set_connected(True)
        open_tracker.apply_state_snapshot(
            _sample_status_payload(
                trading_allowed=False,
                status="RED_LOCKOUT",
                shock_alert=True,
                cooldown_remaining_seconds=180,
                shield_paused=True,
                paused_until=paused_until,
            )
        )
        assert open_tracker.is_trading_safe() is True
        open_tracker.set_connected(False)
        assert open_tracker.is_trading_safe() is True

    _run(scenario())


# ------------------------------------------------------------------------------
# 7. get_lockouts(limit=10) Sync & Async with v3.1.0 Client-Side Fallback
# ------------------------------------------------------------------------------
def test_get_lockouts_v310_client_side_fallback_sync_and_async() -> None:
    mixed_events: List[Dict[str, Any]] = [
        {
            "timestamp_utc": "2026-12-06T03:00:00Z",
            "timestamp_ny": "2026-12-05 22:00:00 EST",
            "status": "GREEN_SCORED",
            "shock_alert": False,
            "cooldown_seconds": 0,
            "directional_bias": 0.1,
            "headline": "Routine green headline 1",
            "matched_triggers": [],
            "source": "rss",
            "raw": "green-1",
        },
        {
            "timestamp_utc": "2026-12-06T03:01:00Z",
            "timestamp_ny": "2026-12-05 22:01:00 EST",
            "status": "RED_LOCKOUT",
            "shock_alert": True,
            "cooldown_seconds": 300,
            "directional_bias": -0.9,
            "headline": "Fed emergency rate hike",
            "matched_triggers": ["emergency", "fed"],
            "source": "rss",
            "raw": "red-1",
        },
        {
            "timestamp_utc": "2026-12-06T03:02:00Z",
            "timestamp_ny": "2026-12-05 22:02:00 EST",
            "status": "GREEN_SCORED",
            "shock_alert": False,
            "cooldown_seconds": 0,
            "directional_bias": 0.02,
            "headline": "Routine green headline 2",
            "matched_triggers": [],
            "source": "rss",
            "raw": "green-2",
        },
        {
            "timestamp_utc": "2026-12-06T03:03:00Z",
            "timestamp_ny": "2026-12-05 22:03:00 EST",
            "status": "SHOCK_EVENT",
            "shock_alert": True,  # Matched via shock_alert is True fallback
            "cooldown_seconds": 180,
            "directional_bias": -0.75,
            "headline": "Geopolitical shock alert",
            "matched_triggers": ["geopolitical"],
            "source": "rss",
            "raw": "red-2",
        },
        {
            "timestamp_utc": "2026-12-06T03:04:00Z",
            "timestamp_ny": "2026-12-05 22:04:00 EST",
            "status": "RED_LOCKOUT",
            "shock_alert": False,  # Matched via status == RED_LOCKOUT fallback
            "cooldown_seconds": 120,
            "directional_bias": -0.6,
            "headline": "CPI print lockout",
            "matched_triggers": ["cpi"],
            "source": "rss",
            "raw": "red-3",
        },
    ]
    seen_requests: List[httpx.Request] = []

    def v310_logs_handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        return httpx.Response(200, json=_sample_logs_payload(mixed_events))

    # Sync WireClient.get_lockouts(limit=10) and slicing to limit=2
    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as wire:
        wire._http = httpx.Client(
            base_url=wire.base_url,
            headers=wire._headers,
            transport=httpx.MockTransport(v310_logs_handler),
        )
        lockouts_10 = wire.get_lockouts(limit=10)
        assert len(lockouts_10) == 3
        assert all(isinstance(e, LogEntry) for e in lockouts_10)
        assert [e.raw for e in lockouts_10] == ["red-1", "red-2", "red-3"]

        lockouts_2 = wire.get_lockouts(limit=2)
        assert len(lockouts_2) == 2
        assert [e.raw for e in lockouts_2] == ["red-1", "red-2"]

    assert seen_requests[0].url.path == "/v1/logs"
    assert seen_requests[0].url.params["status"] == "RED_LOCKOUT"
    assert seen_requests[0].url.params["limit"] == "10"
    assert seen_requests[0].headers["Authorization"] == f"Bearer {TEST_KEY}"
    assert "api_key" not in seen_requests[0].url.params

    # Async AsyncWireClient.get_lockouts(limit=10)
    async def async_scenario() -> None:
        async with AsyncWireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as wire:
            wire._http = httpx.AsyncClient(
                base_url=wire.base_url,
                headers=wire._headers,
                transport=httpx.MockTransport(v310_logs_handler),
            )
            lockouts = await wire.get_lockouts(limit=10)
            assert len(lockouts) == 3
            assert [e.raw for e in lockouts] == ["red-1", "red-2", "red-3"]

            sliced = await wire.get_lockouts(limit=1)
            assert len(sliced) == 1
            assert sliced[0].raw == "red-1"

    _run(async_scenario())


# ------------------------------------------------------------------------------
# 8. v3.2.0 LogEntry Fields & Clean Sync SSE Teardown (Zero Pending Tasks)
# ------------------------------------------------------------------------------
def test_log_entry_v320_lockout_history_fields() -> None:
    entry = LogEntry.from_dict(
        {
            "id": 42,
            "timestamp_utc": "2026-12-13T05:00:00Z",
            "timestamp_ny": "2026-12-13 00:00:00 EST",
            "status": "RED_LOCKOUT",
            "shock_alert": True,
            "trigger_family": "US_CPI",
            "cooldown_seconds": 600,
            "directional_bias": -0.78,
            "headline": "US CPI +0.5% vs +0.3% expected",
            "matched_triggers": ["cpi"],
            "source": "rss",
            "source_domain": "bls.gov",
            "raw": "[RED_LOCKOUT] US CPI +0.5%",
        }
    )
    assert entry.id == 42
    assert entry.trigger_family == "US_CPI"
    assert entry.source_domain == "bls.gov"
    assert entry.cooldown_seconds == 600

    # Backward compatibility when optional v3.2.0 fields are omitted
    legacy = LogEntry.from_dict({"status": "GREEN_SCORED", "headline": "Quiet session", "raw": "ok"})
    assert legacy.id is None
    assert legacy.trigger_family is None
    assert legacy.source_domain is None


def test_sync_sse_stop_tears_down_cleanly_without_pending_task_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time as _time

    class _FakeIdleSseResponse:
        status_code = 200
        headers: Dict[str, str] = {"content-type": "text/event-stream"}

        async def __aenter__(self) -> "_FakeIdleSseResponse":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        async def aiter_lines(self):
            yield "event: connection_established"
            yield 'data: {"type":"connection_established","api_version":"v1","server":"WIRE/3.2.0","transport":"sse","subscriber":"desk","plan":"pro","max_connections":5,"active_connections":1,"timestamp":"2026-12-13T05:00:00Z"}'
            yield ""
            yield "event: state_snapshot"
            yield 'data: {"type":"state_snapshot","api_version":"v1","server":"WIRE/3.2.0","timestamp":"2026-12-13T05:00:00Z","trading_allowed":true,"status":"GREEN_CLEAR","shock_alert":false,"cooldown_remaining_seconds":0,"directional_bias":0.0,"last_headline":"Quiet","matched_triggers":[],"last_updated_utc":"2026-12-13T05:00:00Z","last_updated_ny":"2026-12-13 00:00:00 EST","shield_paused":false,"paused_until":null}'
            yield ""
            await asyncio.sleep(60.0)

    class _FakeSseClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "_FakeSseClient":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        def stream(
            self, method: str, url: str, headers: Optional[Dict[str, str]] = None
        ) -> _FakeIdleSseResponse:
            return _FakeIdleSseResponse()

    monkeypatch.setattr(wc.httpx, "AsyncClient", _FakeSseClient)

    with WireClient(TEST_KEY, base_url="https://wire.sovereigngrid.app") as wire:
        wire.start(transport="sse")
        assert wire.wait_until_ready(timeout=5.0) is True
        assert wire.is_trading_safe() is True

        t0 = _time.monotonic()
        wire.stop(timeout=5.0)
        elapsed = _time.monotonic() - t0
        assert elapsed < 1.5
        assert wire.is_connected is False
