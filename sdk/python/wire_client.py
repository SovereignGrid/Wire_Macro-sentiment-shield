"""
WIRE — Macro Sentiment Shield & Circuit-Breaker API (Python SDK)
================================================================

Production-ready synchronous (`WireClient`) and asynchronous (`AsyncWireClient`)
read-only subscriber clients for **WIRE — Macro Sentiment Shield** (`/v1/*`).

Supported transports & endpoints:
- WebSocket : `wss://wire.sovereigngrid.app/v1/ws`
  (sub-millisecond push, immediate `connection_established` + `state_snapshot`)
- SSE       : `https://wire.sovereigngrid.app/v1/stream`
  (HTTP/1.1 Server-Sent Events, 15s keepalive heartbeats, proxy-friendly)
- REST      : `GET /v1/status`, `GET /v1/logs` (including `get_lockouts(limit=10)`)

Authentication:
- Strict header-only auth (`Authorization: Bearer <WIRE_API_KEY>` or
  `X-API-Key: <WIRE_API_KEY>`).
- Never sends API keys in URL query strings.
- Never logs or prints raw API keys.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import urlparse, urlunparse

import httpx

try:
    import websockets
    from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

    try:
        from websockets.asyncio.client import connect as _ws_connect
    except ImportError:  # websockets < 14 fallback
        from websockets import connect as _ws_connect  # type: ignore[assignment]
except ImportError:  # pragma: no cover - optional if user only uses REST/SSE
    websockets = None  # type: ignore[assignment]
    _ws_connect = None  # type: ignore[assignment]
    ConnectionClosed = Exception  # type: ignore[assignment,misc]
    InvalidStatus = Exception  # type: ignore[assignment,misc]
    WebSocketException = Exception  # type: ignore[assignment,misc]

__version__ = "3.2.0"
__all__ = [
    "__version__",
    "DEFAULT_BASE_URL",
    "DEFAULT_WS_URL",
    "DEFAULT_SSE_URL",
    "AsyncWireClient",
    "WireClient",
    "WireState",
    "MacroEvent",
    "CooldownCleared",
    "ConnectionInfo",
    "LogEntry",
    "LogsResponse",
    "WireError",
    "WireAuthError",
    "WireConnectionLimitError",
    "WireRateLimitError",
    "WireStateTracker",
]

logger = logging.getLogger("wire.sdk")

DEFAULT_BASE_URL = "https://wire.sovereigngrid.app"
DEFAULT_WS_URL = "wss://wire.sovereigngrid.app/v1/ws"
DEFAULT_SSE_URL = "https://wire.sovereigngrid.app/v1/stream"

FailMode = Literal["open", "closed"]
TransportMode = Literal["ws", "sse"]
AuthHeaderMode = Literal["bearer", "x-api-key"]

Callback = Callable[[Any], Union[None, Awaitable[None]]]


# ------------------------------------------------------------------------------
# Exceptions
# ------------------------------------------------------------------------------
class WireError(Exception):
    """Base exception for WIRE SDK errors."""

    def __init__(self, message: str, *, code: Optional[int] = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class WireAuthError(WireError):
    """Raised on HTTP 401/403 or WS/SSE auth_error/auth_revoked (1008, 4001, 4003)."""

    def __init__(self, message: str, *, code: int = 4003) -> None:
        super().__init__(message, code=code)


class WireConnectionLimitError(WireError):
    """Raised when the per-key shared WS+SSE concurrency cap is hit (code 4009)."""

    def __init__(
        self,
        message: str,
        *,
        code: int = 4009,
        plan: Optional[str] = None,
        max_connections: Optional[int] = None,
        active_connections: Optional[int] = None,
    ) -> None:
        super().__init__(message, code=code)
        self.plan = plan
        self.max_connections = max_connections
        self.active_connections = active_connections


class WireRateLimitError(WireError):
    """Raised on REST/SSE/WS HTTP 429 sliding-window rate limit exceeded."""

    def __init__(
        self,
        message: str,
        *,
        retry_after: int = 1,
        limit: Optional[int] = None,
        remaining: Optional[int] = None,
    ) -> None:
        super().__init__(message, code=429)
        self.retry_after = max(1, int(retry_after))
        self.limit = limit
        self.remaining = remaining


# ------------------------------------------------------------------------------
# Internal Parsing Helpers
# ------------------------------------------------------------------------------
def _parse_optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_retry_after(header_value: Optional[str]) -> int:
    raw = (header_value or "").strip()
    if not raw:
        return 1
    try:
        return max(1, int(float(raw)))
    except ValueError:
        return 1


# ------------------------------------------------------------------------------
# Typed Payload Models
# ------------------------------------------------------------------------------
@dataclass(frozen=True)
class ConnectionInfo:
    transport: str
    subscriber: str
    plan: str
    max_connections: int
    active_connections: int
    timestamp: str
    server: str = ""
    api_version: str = "v1"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ConnectionInfo":
        return cls(
            transport=str(data.get("transport", "ws")),
            subscriber=str(data.get("subscriber", "")),
            plan=str(data.get("plan", "")),
            max_connections=int(
                data.get("max_connections", data.get("max_ws_connections", 0)) or 0
            ),
            active_connections=int(data.get("active_connections", 0) or 0),
            timestamp=str(data.get("timestamp", "")),
            server=str(data.get("server", "")),
            api_version=str(data.get("api_version", "v1")),
        )


@dataclass(frozen=True)
class WireState:
    trading_allowed: bool
    status: str  # "GREEN_CLEAR" | "RED_LOCKOUT"
    shock_alert: bool
    cooldown_remaining_seconds: int
    directional_bias: float
    last_headline: str
    matched_triggers: Tuple[str, ...] = field(default_factory=tuple)
    last_updated_utc: str = ""
    last_updated_ny: str = ""
    timestamp: str = ""
    subscriber: Optional[str] = None
    plan: Optional[str] = None
    server: str = ""
    api_version: str = "v1"
    hydrated: bool = True
    shield_paused: bool = False
    paused_until: Optional[str] = None

    @property
    def is_paused(self) -> bool:
        return self.shield_paused

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WireState":
        allowed = bool(data.get("trading_allowed", True))
        return cls(
            trading_allowed=allowed,
            status=str(data.get("status") or ("GREEN_CLEAR" if allowed else "RED_LOCKOUT")),
            shock_alert=bool(data.get("shock_alert", False)),
            cooldown_remaining_seconds=max(
                0, int(data.get("cooldown_remaining_seconds", 0) or 0)
            ),
            directional_bias=float(data.get("directional_bias", 0.0) or 0.0),
            last_headline=str(data.get("last_headline", "")),
            matched_triggers=tuple(str(t) for t in (data.get("matched_triggers") or [])),
            last_updated_utc=str(data.get("last_updated_utc", "")),
            last_updated_ny=str(data.get("last_updated_ny", "")),
            timestamp=str(data.get("timestamp", "")),
            subscriber=data.get("subscriber"),
            plan=data.get("plan"),
            server=str(data.get("server", "")),
            api_version=str(data.get("api_version", "v1")),
            hydrated=True,
            shield_paused=bool(data.get("shield_paused", False)),
            paused_until=_parse_optional_str(data.get("paused_until")),
        )


@dataclass(frozen=True)
class MacroEvent:
    timestamp: str
    timestamp_ny: str
    headline: str
    directional_bias: float
    shock_alert: bool
    trading_allowed: bool
    status: str
    cooldown_seconds: int
    cooldown_remaining_seconds: int
    matched_triggers: Tuple[str, ...]
    source: str
    server: str = ""
    api_version: str = "v1"
    shield_paused: bool = False
    paused_until: Optional[str] = None

    @property
    def is_paused(self) -> bool:
        return self.shield_paused

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MacroEvent":
        allowed = bool(data.get("trading_allowed", not bool(data.get("shock_alert", False))))
        return cls(
            timestamp=str(data.get("timestamp", "")),
            timestamp_ny=str(data.get("timestamp_ny", "")),
            headline=str(data.get("headline", "")),
            directional_bias=float(data.get("directional_bias", 0.0) or 0.0),
            shock_alert=bool(data.get("shock_alert", False)),
            trading_allowed=allowed,
            status=str(data.get("status") or ("GREEN_CLEAR" if allowed else "RED_LOCKOUT")),
            cooldown_seconds=max(0, int(data.get("cooldown_seconds", 0) or 0)),
            cooldown_remaining_seconds=max(
                0,
                int(
                    data.get(
                        "cooldown_remaining_seconds",
                        data.get("cooldown_seconds", 0),
                    )
                    or 0
                ),
            ),
            matched_triggers=tuple(str(t) for t in (data.get("matched_triggers") or [])),
            source=str(data.get("source", "rss")),
            server=str(data.get("server", "")),
            api_version=str(data.get("api_version", "v1")),
            shield_paused=bool(data.get("shield_paused", False)),
            paused_until=_parse_optional_str(data.get("paused_until")),
        )


@dataclass(frozen=True)
class CooldownCleared:
    timestamp: str
    timestamp_ny: str
    trading_allowed: bool = True
    status: str = "GREEN_CLEAR"
    shock_alert: bool = False
    cooldown_remaining_seconds: int = 0
    reason: str = "admin_override"
    cleared_by: str = "admin"
    server: str = ""
    api_version: str = "v1"
    shield_paused: bool = False
    paused_until: Optional[str] = None

    @property
    def is_paused(self) -> bool:
        return self.shield_paused

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CooldownCleared":
        return cls(
            timestamp=str(data.get("timestamp", "")),
            timestamp_ny=str(data.get("timestamp_ny", "")),
            trading_allowed=bool(data.get("trading_allowed", True)),
            status=str(data.get("status", "GREEN_CLEAR")),
            shock_alert=bool(data.get("shock_alert", False)),
            cooldown_remaining_seconds=max(
                0, int(data.get("cooldown_remaining_seconds", 0) or 0)
            ),
            reason=str(data.get("reason", "admin_override")),
            cleared_by=str(data.get("cleared_by", "admin")),
            server=str(data.get("server", "")),
            api_version=str(data.get("api_version", "v1")),
            shield_paused=bool(data.get("shield_paused", False)),
            paused_until=_parse_optional_str(data.get("paused_until")),
        )


@dataclass(frozen=True)
class LogEntry:
    timestamp_utc: Optional[str]
    timestamp_ny: Optional[str]
    status: str
    shock_alert: bool
    cooldown_seconds: int
    directional_bias: float
    headline: str
    matched_triggers: Tuple[str, ...]
    source: str
    raw: str
    id: Optional[int] = None
    trigger_family: Optional[str] = None
    source_domain: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LogEntry":
        raw_id = data.get("id")
        return cls(
            timestamp_utc=data.get("timestamp_utc"),
            timestamp_ny=data.get("timestamp_ny"),
            status=str(data.get("status", "UNKNOWN")),
            shock_alert=bool(data.get("shock_alert", False)),
            cooldown_seconds=max(0, int(data.get("cooldown_seconds", 0) or 0)),
            directional_bias=float(data.get("directional_bias", 0.0) or 0.0),
            headline=str(data.get("headline", "")),
            matched_triggers=tuple(str(t) for t in (data.get("matched_triggers") or [])),
            source=str(data.get("source", "rss")),
            raw=str(data.get("raw", "")),
            id=int(raw_id) if raw_id is not None else None,
            trigger_family=_parse_optional_str(data.get("trigger_family")),
            source_domain=_parse_optional_str(data.get("source_domain")),
        )


@dataclass(frozen=True)
class LogsResponse:
    timestamp: str
    total_logged_events: int
    returned_count: int
    events: Tuple[LogEntry, ...]
    logs: Tuple[str, ...]
    server: str = ""
    api_version: str = "v1"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LogsResponse":
        return cls(
            timestamp=str(data.get("timestamp", "")),
            total_logged_events=max(0, int(data.get("total_logged_events", 0) or 0)),
            returned_count=max(0, int(data.get("returned_count", 0) or 0)),
            events=tuple(LogEntry.from_dict(e) for e in (data.get("events") or [])),
            logs=tuple(str(line) for line in (data.get("logs") or [])),
            server=str(data.get("server", "")),
            api_version=str(data.get("api_version", "v1")),
        )


# ------------------------------------------------------------------------------
# URL & Auth Helpers
# ------------------------------------------------------------------------------
def _normalize_http_base(base_url: str) -> str:
    cleaned = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if not cleaned:
        cleaned = DEFAULT_BASE_URL
    parsed = urlparse(cleaned)
    path = parsed.path.rstrip("/")
    if parsed.scheme in ("ws", "wss"):
        scheme = "https" if parsed.scheme == "wss" else "http"
        for suffix in ("/v1/ws", "/v1/stream"):
            if path.endswith(suffix):
                path = path[: -len(suffix)]
        return urlunparse((scheme, parsed.netloc, path, "", "", ""))
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported base_url scheme: '{parsed.scheme}' (expected http/https)")
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def _derive_ws_url(http_base: str, path: str = "/v1/ws") -> str:
    parsed = urlparse(http_base)
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    base_path = parsed.path.rstrip("/")
    return urlunparse((ws_scheme, parsed.netloc, f"{base_path}{path}", "", "", ""))


def _normalize_ws_url(ws_url: str) -> str:
    cleaned = (ws_url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme in ("http", "https"):
        scheme = "wss" if parsed.scheme == "https" else "ws"
        return urlunparse((scheme, parsed.netloc, parsed.path, "", "", ""))
    if parsed.scheme not in ("ws", "wss"):
        raise ValueError(f"Unsupported ws_url scheme: '{parsed.scheme}' (expected ws/wss)")
    if parsed.query:
        raise ValueError("ws_url must not include query parameters; use header authentication.")
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _normalize_sse_url(sse_url: str) -> str:
    cleaned = (sse_url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported sse_url scheme: '{parsed.scheme}' (expected http/https)")
    if parsed.query:
        raise ValueError("sse_url must not include query parameters; use header authentication.")
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _build_auth_headers(api_key: str, mode: AuthHeaderMode = "bearer") -> Dict[str, str]:
    clean = (api_key or "").strip()
    if not clean:
        raise ValueError("api_key must be a non-empty string.")
    if mode == "x-api-key":
        return {"X-API-Key": clean}
    if mode == "bearer":
        return {"Authorization": f"Bearer {clean}"}
    raise ValueError("auth_header must be 'bearer' or 'x-api-key'.")


def _compute_backoff(
    attempt: int,
    *,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    jitter_ratio: float = 0.25,
) -> float:
    exp = min(max_delay, base_delay * (2.0 ** max(0, attempt - 1)))
    jitter = exp * jitter_ratio * random.random()
    return min(max_delay, exp + jitter)


def _ws_connect_headers_kwarg() -> str:
    """Detect whether installed websockets uses additional_headers (>=14) or extra_headers."""
    if _ws_connect is None:
        return "additional_headers"
    try:
        sig = inspect.signature(_ws_connect)
        if "additional_headers" in sig.parameters:
            return "additional_headers"
        if "extra_headers" in sig.parameters:
            return "extra_headers"
    except (TypeError, ValueError):
        pass
    return "additional_headers"


def _parse_http_error(resp: httpx.Response) -> WireError:
    status = resp.status_code
    detail = ""
    try:
        body = resp.json()
        if isinstance(body, dict):
            detail = str(body.get("detail") or body.get("message") or "")
    except Exception:
        detail = (resp.text or "").strip()[:200]

    if status == 401:
        return WireAuthError(detail or "Unauthorized: Invalid or missing API key.", code=401)
    if status == 403:
        return WireAuthError(detail or "Forbidden: API key revoked or expired.", code=4003)
    if status == 429:
        wire_err_code = (resp.headers.get("x-wire-error-code") or "").strip()
        if wire_err_code == "4009":
            return WireConnectionLimitError(
                detail or "Concurrent connection limit exceeded (code 4009).",
                code=4009,
            )
        retry_after = _parse_retry_after(resp.headers.get("retry-after"))
        limit_raw = resp.headers.get("x-ratelimit-limit")
        limit_val = int(limit_raw) if (limit_raw and limit_raw.isdigit()) else None
        rem_raw = resp.headers.get("x-ratelimit-remaining")
        rem_val = int(rem_raw) if (rem_raw and rem_raw.isdigit()) else None
        return WireRateLimitError(
            detail or f"Rate limit exceeded (Retry-After: {retry_after}s).",
            retry_after=retry_after,
            limit=limit_val,
            remaining=rem_val,
        )
    return WireError(detail or f"WIRE HTTP error {status}", code=status)


def _filter_lockouts(events: Tuple[LogEntry, ...], limit: int) -> List[LogEntry]:
    """Client-side fallback filter for v3.1.0 servers that ignore ?status=RED_LOCKOUT."""
    bounded = max(1, min(500, int(limit)))
    return [
        entry
        for entry in events
        if entry.status == "RED_LOCKOUT" or entry.shock_alert is True
    ][:bounded]


# ------------------------------------------------------------------------------
# Thread-Safe State Machine (Monotonic Cooldown + Fail-Open / Fail-Closed)
# ------------------------------------------------------------------------------
class WireStateTracker:
    """
    Thread-safe local mirror of WIRE's circuit-breaker state.
    - Tracks local monotonic cooldown expiry so `is_trading_safe()` is O(1) with zero I/O.
    - Hydrates immediately from `state_snapshot` or `/v1/status`.
    - Resets immediately to `GREEN_CLEAR` on `cooldown_cleared`.
    - Surfaces `shield_paused` / `is_paused` and `paused_until` while keeping
      `is_trading_safe()` `True` during soft bypass (`trading_allowed=True` + `shield_paused=True`).
    - Enforces `fail_mode="open" | "closed"` when disconnected or after auth revocation.
    """

    def __init__(self, *, fail_mode: FailMode = "open") -> None:
        if fail_mode not in ("open", "closed"):
            raise ValueError("fail_mode must be 'open' or 'closed'")
        self.fail_mode: FailMode = fail_mode
        self._lock = threading.Lock()
        self._connected: bool = False
        self._hydrated: bool = False
        self._fatal_error: Optional[WireError] = None
        self._connection_info: Optional[ConnectionInfo] = None

        self._trading_allowed: bool = fail_mode == "open"
        self._shock_alert: bool = False
        self._cooldown_expiry_mono: float = 0.0
        self._directional_bias: float = 0.0
        self._last_headline: str = ""
        self._matched_triggers: Tuple[str, ...] = ()
        self._last_updated_utc: str = ""
        self._last_updated_ny: str = ""
        self._timestamp: str = ""
        self._subscriber: Optional[str] = None
        self._plan: Optional[str] = None
        self._server: str = ""
        self._api_version: str = "v1"
        self._shield_paused: bool = False
        self._paused_until: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    @property
    def is_hydrated(self) -> bool:
        with self._lock:
            return self._hydrated

    @property
    def fatal_error(self) -> Optional[WireError]:
        with self._lock:
            return self._fatal_error

    @property
    def connection_info(self) -> Optional[ConnectionInfo]:
        with self._lock:
            return self._connection_info

    @property
    def shield_paused(self) -> bool:
        with self._lock:
            return self._shield_paused

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._shield_paused

    @property
    def paused_until(self) -> Optional[str]:
        with self._lock:
            return self._paused_until

    def set_connected(self, connected: bool, info: Optional[ConnectionInfo] = None) -> None:
        with self._lock:
            self._connected = connected
            if info is not None:
                self._connection_info = info
                self._subscriber = info.subscriber
                self._plan = info.plan
                self._server = info.server
                self._api_version = info.api_version

    def set_fatal_error(self, exc: WireError) -> None:
        with self._lock:
            self._connected = False
            self._fatal_error = exc

    def _refresh_timer_locked(self, now_mono: float) -> int:
        if not self._trading_allowed and self._cooldown_expiry_mono > 0.0:
            rem = int(round(self._cooldown_expiry_mono - now_mono))
            if rem <= 0:
                self._trading_allowed = True
                self._shock_alert = False
                self._cooldown_expiry_mono = 0.0
                self._matched_triggers = ()
                return 0
            return rem
        return 0

    def _snapshot_locked(self, now_mono: float) -> WireState:
        remaining = self._refresh_timer_locked(now_mono)
        allowed = self._effective_allowed_locked(remaining)
        return WireState(
            trading_allowed=allowed,
            status="GREEN_CLEAR" if allowed else "RED_LOCKOUT",
            shock_alert=self._shock_alert if remaining > 0 or not self._trading_allowed else False,
            cooldown_remaining_seconds=remaining,
            directional_bias=self._directional_bias,
            last_headline=self._last_headline,
            matched_triggers=self._matched_triggers,
            last_updated_utc=self._last_updated_utc,
            last_updated_ny=self._last_updated_ny,
            timestamp=self._timestamp,
            subscriber=self._subscriber,
            plan=self._plan,
            server=self._server,
            api_version=self._api_version,
            hydrated=self._hydrated,
            shield_paused=self._shield_paused,
            paused_until=self._paused_until,
        )

    def _effective_allowed_locked(self, remaining: int) -> bool:
        # Active unexpired unpaused lockout always blocks trading regardless of fail_mode
        if not self._shield_paused:
            if not self._trading_allowed and remaining > 0:
                return False
            if not self._trading_allowed and self._cooldown_expiry_mono == 0.0 and self._hydrated:
                return False
        # Unhydrated, disconnected, or fatal error -> apply fail_mode policy
        if self._fatal_error is not None or not self._hydrated or not self._connected:
            return self.fail_mode == "open"
        # Connected, hydrated, healthy: soft bypass when shield_paused is True
        if self._shield_paused:
            return True
        return self._trading_allowed

    def is_trading_safe(self) -> bool:
        """O(1) local order-entry gate check (zero network/disk I/O)."""
        now_mono = time.monotonic()
        with self._lock:
            remaining = self._refresh_timer_locked(now_mono)
            return self._effective_allowed_locked(remaining)

    def get_state(self) -> WireState:
        now_mono = time.monotonic()
        with self._lock:
            return self._snapshot_locked(now_mono)

    def apply_state_snapshot(self, payload: Dict[str, Any]) -> Tuple[WireState, bool]:
        """Apply `state_snapshot` or `/v1/status` payload. Returns (new_state, state_changed)."""
        now_mono = time.monotonic()
        with self._lock:
            prev_allowed = self._effective_allowed_locked(self._refresh_timer_locked(now_mono))
            prev_paused = self._shield_paused
            allowed = bool(payload.get("trading_allowed", True))
            remaining = max(0, int(payload.get("cooldown_remaining_seconds", 0) or 0))
            self._hydrated = True
            self._trading_allowed = allowed
            self._shock_alert = bool(payload.get("shock_alert", not allowed))
            self._cooldown_expiry_mono = (now_mono + remaining) if (not allowed and remaining > 0) else 0.0
            self._directional_bias = float(payload.get("directional_bias", 0.0) or 0.0)
            self._last_headline = str(payload.get("last_headline", ""))
            self._matched_triggers = tuple(str(t) for t in (payload.get("matched_triggers") or []))
            self._last_updated_utc = str(payload.get("last_updated_utc", ""))
            self._last_updated_ny = str(payload.get("last_updated_ny", ""))
            self._timestamp = str(payload.get("timestamp", ""))
            self._shield_paused = bool(payload.get("shield_paused", False))
            self._paused_until = _parse_optional_str(payload.get("paused_until"))
            if payload.get("subscriber") is not None:
                self._subscriber = str(payload["subscriber"])
            if payload.get("plan") is not None:
                self._plan = str(payload["plan"])
            if payload.get("server"):
                self._server = str(payload["server"])
            if payload.get("api_version"):
                self._api_version = str(payload["api_version"])

            new_state = self._snapshot_locked(now_mono)
            changed = (new_state.trading_allowed != prev_allowed) or (
                new_state.shield_paused != prev_paused
            )
            return new_state, changed

    def apply_macro_event(self, payload: Dict[str, Any]) -> Tuple[MacroEvent, WireState, bool]:
        """Apply live `macro_event` payload. Returns (event, new_state, state_changed)."""
        event = MacroEvent.from_dict(payload)
        now_mono = time.monotonic()
        with self._lock:
            prev_allowed = self._effective_allowed_locked(self._refresh_timer_locked(now_mono))
            prev_paused = self._shield_paused
            self._hydrated = True
            self._directional_bias = event.directional_bias
            if event.headline:
                self._last_headline = event.headline
            self._last_updated_utc = event.timestamp
            self._last_updated_ny = event.timestamp_ny
            self._timestamp = event.timestamp
            if event.server:
                self._server = event.server
            if "shield_paused" in payload:
                self._shield_paused = event.shield_paused
            if "paused_until" in payload or "shield_paused" in payload:
                self._paused_until = event.paused_until

            rem = event.cooldown_remaining_seconds or event.cooldown_seconds
            if self._shield_paused:
                # Soft bypass: shield is paused; preserve trading bypass while recording telemetry
                self._trading_allowed = event.trading_allowed
                self._shock_alert = event.shock_alert
                if not event.trading_allowed and rem > 0:
                    new_expiry = now_mono + rem
                    if new_expiry > self._cooldown_expiry_mono:
                        self._cooldown_expiry_mono = new_expiry
                elif event.trading_allowed:
                    self._cooldown_expiry_mono = 0.0
                if event.matched_triggers:
                    self._matched_triggers = event.matched_triggers
            elif not event.trading_allowed or (event.shock_alert and rem > 0):
                self._trading_allowed = False
                self._shock_alert = True
                if rem > 0:
                    new_expiry = now_mono + rem
                    if new_expiry > self._cooldown_expiry_mono:
                        self._cooldown_expiry_mono = new_expiry
                if event.matched_triggers:
                    self._matched_triggers = event.matched_triggers
            else:
                # Server confirms GREEN_CLEAR and no active lockout remains
                if self._cooldown_expiry_mono <= now_mono:
                    self._trading_allowed = True
                    self._shock_alert = False
                    self._cooldown_expiry_mono = 0.0
                    self._matched_triggers = ()

            new_state = self._snapshot_locked(now_mono)
            changed = (new_state.trading_allowed != prev_allowed) or (
                new_state.shield_paused != prev_paused
            )
            return event, new_state, changed

    def apply_cooldown_cleared(self, payload: Dict[str, Any]) -> Tuple[CooldownCleared, WireState, bool]:
        """Apply `cooldown_cleared` override immediately -> GREEN_CLEAR."""
        cleared = CooldownCleared.from_dict(payload)
        now_mono = time.monotonic()
        with self._lock:
            prev_allowed = self._effective_allowed_locked(self._refresh_timer_locked(now_mono))
            prev_paused = self._shield_paused
            self._hydrated = True
            self._trading_allowed = True
            self._shock_alert = False
            self._cooldown_expiry_mono = 0.0
            self._matched_triggers = ()
            if "shield_paused" in payload:
                self._shield_paused = cleared.shield_paused
            if "paused_until" in payload or "shield_paused" in payload:
                self._paused_until = cleared.paused_until
            if cleared.timestamp:
                self._last_updated_utc = cleared.timestamp
                self._timestamp = cleared.timestamp
            if cleared.timestamp_ny:
                self._last_updated_ny = cleared.timestamp_ny
            if cleared.server:
                self._server = cleared.server

            new_state = self._snapshot_locked(now_mono)
            changed = (new_state.trading_allowed != prev_allowed) or (
                new_state.shield_paused != prev_paused
            )
            return cleared, new_state, changed


# ------------------------------------------------------------------------------
# Asynchronous WIRE Client (WS /v1/ws, SSE /v1/stream, REST /v1/status & /v1/logs)
# ------------------------------------------------------------------------------
class AsyncWireClient:
    """
    Asynchronous WIRE — Macro Sentiment Shield subscriber client.

    Supports:
    - REST `get_status()`, `get_logs(limit=20)`, and `get_lockouts(limit=10)`
    - Streaming `run_ws()` (`wss://wire.sovereigngrid.app/v1/ws`) and
      `run_sse()` (`https://wire.sovereigngrid.app/v1/stream`)
    - Managed background lifecycle `start(transport="ws"|"sse")` / `stop()`
    - Immediate `connection_established` + `state_snapshot` hydration
    - `cooldown_cleared` instant lockout reset
    - `shield_paused` / `is_paused` and `paused_until` soft-bypass surfacing
    - `4003` / `4001` / `1008` fatal auth handling (stops immediately; zero reconnect spam)
    - `4009` concurrency cap handling (WS close 4009 & SSE HTTP 429 + `X-WIRE-Error-Code: 4009`)
    - HTTP `429` `Retry-After` handling
    - Exponential backoff + jitter reconnect & keepalive watchdog
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        ws_url: Optional[str] = None,
        sse_url: Optional[str] = None,
        fail_mode: FailMode = "open",
        auth_header: AuthHeaderMode = "bearer",
        reconnect_base_delay: float = 1.0,
        reconnect_max_delay: float = 30.0,
        ws_ping_interval: float = 20.0,
        ws_ping_timeout: float = 10.0,
        sse_read_timeout: float = 45.0,
        rest_timeout: float = 10.0,
        stop_on_connection_limit: bool = True,
        on_connected: Optional[Callback] = None,
        on_disconnected: Optional[Callback] = None,
        on_state_changed: Optional[Callback] = None,
        on_macro_event: Optional[Callback] = None,
        on_shock_alert: Optional[Callback] = None,
        on_cooldown_cleared: Optional[Callback] = None,
        on_heartbeat: Optional[Callback] = None,
        on_auth_error: Optional[Callback] = None,
        on_connection_limit: Optional[Callback] = None,
    ) -> None:
        self.base_url = _normalize_http_base(base_url)
        self.ws_url = (
            _normalize_ws_url(ws_url)
            if ws_url is not None
            else _derive_ws_url(self.base_url, "/v1/ws")
        )
        self.sse_url = (
            _normalize_sse_url(sse_url)
            if sse_url is not None
            else f"{self.base_url}/v1/stream"
        )
        self._headers = _build_auth_headers(api_key, auth_header)
        self.fail_mode: FailMode = fail_mode
        self.reconnect_base_delay = max(0.1, float(reconnect_base_delay))
        self.reconnect_max_delay = max(self.reconnect_base_delay, float(reconnect_max_delay))
        self.ws_ping_interval = max(2.0, float(ws_ping_interval))
        self.ws_ping_timeout = max(1.0, float(ws_ping_timeout))
        self.sse_read_timeout = max(5.0, float(sse_read_timeout))
        self.rest_timeout = max(1.0, float(rest_timeout))
        self.stop_on_connection_limit = bool(stop_on_connection_limit)

        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.on_state_changed = on_state_changed
        self.on_macro_event = on_macro_event
        self.on_shock_alert = on_shock_alert
        self.on_cooldown_cleared = on_cooldown_cleared
        self.on_heartbeat = on_heartbeat
        self.on_auth_error = on_auth_error
        self.on_connection_limit = on_connection_limit

        self.state = WireStateTracker(fail_mode=fail_mode)
        self._http: Optional[httpx.AsyncClient] = None
        self._stop_event = asyncio.Event()
        self._ready_event = asyncio.Event()
        self._task: Optional[asyncio.Task[None]] = None
        self._last_error: Optional[WireError] = None

    def __repr__(self) -> str:
        return (
            f"AsyncWireClient(base_url={self.base_url!r}, ws_url={self.ws_url!r}, "
            f"fail_mode={self.fail_mode!r}, connected={self.is_connected})"
        )

    @property
    def is_connected(self) -> bool:
        return self.state.is_connected

    @property
    def is_paused(self) -> bool:
        return self.state.is_paused

    @property
    def shield_paused(self) -> bool:
        return self.state.shield_paused

    @property
    def paused_until(self) -> Optional[str]:
        return self.state.paused_until

    @property
    def last_error(self) -> Optional[WireError]:
        return self._last_error

    def is_trading_safe(self) -> bool:
        """O(1) local gate check honoring cooldown timer, soft bypass pause, and `fail_mode`."""
        return self.state.is_trading_safe()

    def get_cached_state(self) -> WireState:
        return self.state.get_state()

    def _get_http(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                headers=self._headers,
                timeout=httpx.Timeout(self.rest_timeout),
            )
        return self._http

    async def aclose(self) -> None:
        await self.stop()
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()
            self._http = None

    async def __aenter__(self) -> "AsyncWireClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def _invoke(self, cb: Optional[Callback], arg: Any) -> None:
        if cb is None:
            return
        try:
            res = cb(arg)
            if inspect.isawaitable(res):
                await res
        except Exception as exc:
            logger.warning("WIRE SDK callback raised an exception: %s", exc)

    # ------------------------------------------------------------------
    # REST Endpoints: GET /v1/status & GET /v1/logs (+ get_lockouts)
    # ------------------------------------------------------------------
    async def get_status(self, *, retry_on_429: bool = False) -> WireState:
        """Query `GET /v1/status`, hydrate local state, and return `WireState`."""
        client = self._get_http()
        for attempt in range(2):
            resp = await client.get("/v1/status")
            if resp.status_code == 200:
                payload = resp.json()
                self.state.apply_state_snapshot(payload)
                return WireState.from_dict(payload)
            err = _parse_http_error(resp)
            if isinstance(err, WireRateLimitError) and retry_on_429 and attempt == 0:
                await asyncio.sleep(min(err.retry_after, 60))
                continue
            if isinstance(err, WireAuthError):
                self._last_error = err
                self.state.set_fatal_error(err)
                await self._invoke(self.on_auth_error, err)
            raise err
        raise WireError("Unexpected status retry termination")  # pragma: no cover

    async def get_logs(
        self,
        limit: int = 20,
        *,
        status: Optional[str] = None,
        retry_on_429: bool = False,
    ) -> LogsResponse:
        """Query `GET /v1/logs?limit=N` (1..500), with optional `status` filter."""
        bounded = max(1, min(500, int(limit)))
        params: Dict[str, Any] = {"limit": bounded}
        if status:
            params["status"] = str(status).strip()
        client = self._get_http()
        for attempt in range(2):
            resp = await client.get("/v1/logs", params=params)
            if resp.status_code == 200:
                return LogsResponse.from_dict(resp.json())
            err = _parse_http_error(resp)
            if isinstance(err, WireRateLimitError) and retry_on_429 and attempt == 0:
                await asyncio.sleep(min(err.retry_after, 60))
                continue
            if isinstance(err, WireAuthError):
                self._last_error = err
                self.state.set_fatal_error(err)
                await self._invoke(self.on_auth_error, err)
            raise err
        raise WireError("Unexpected logs retry termination")  # pragma: no cover

    async def get_lockouts(
        self,
        limit: int = 10,
        *,
        retry_on_429: bool = False,
    ) -> List[LogEntry]:
        """
        Fetch recent `RED_LOCKOUT` events via `GET /v1/logs?status=RED_LOCKOUT&limit=<limit>`.

        Includes graceful client-side fallback for `v3.1.0` servers (filters returned
        events to `status == "RED_LOCKOUT"` or `shock_alert is True` and slices to `limit`).
        """
        bounded = max(1, min(500, int(limit)))
        logs_resp = await self.get_logs(
            limit=bounded,
            status="RED_LOCKOUT",
            retry_on_429=retry_on_429,
        )
        return _filter_lockouts(logs_resp.events, bounded)

    # ------------------------------------------------------------------
    # Unified Event Dispatcher (WS & SSE Share Identical v1 Envelope)
    # ------------------------------------------------------------------
    async def _handle_wire_frame(self, payload: Dict[str, Any]) -> Optional[str]:
        """
        Process a canonical WIRE v1 frame.
        Returns `"stop_auth"`, `"stop_cap"`, or `None` to keep streaming.
        """
        ev_type = str(payload.get("type") or "").strip().lower()

        if ev_type == "connection_established":
            info = ConnectionInfo.from_dict(payload)
            self.state.set_connected(True, info)
            await self._invoke(self.on_connected, info)
            return None

        if ev_type == "state_snapshot":
            new_state, changed = self.state.apply_state_snapshot(payload)
            self._ready_event.set()
            await self._invoke(self.on_state_changed, new_state)
            if changed and new_state.shock_alert and not new_state.trading_allowed:
                logger.info(
                    "WIRE hydrated into active RED_LOCKOUT (%ss remaining)",
                    new_state.cooldown_remaining_seconds,
                )
            return None

        if ev_type == "macro_event":
            event, new_state, changed = self.state.apply_macro_event(payload)
            await self._invoke(self.on_macro_event, event)
            if event.shock_alert or not event.trading_allowed:
                await self._invoke(self.on_shock_alert, event)
            if changed:
                await self._invoke(self.on_state_changed, new_state)
            return None

        if ev_type == "cooldown_cleared":
            cleared, new_state, changed = self.state.apply_cooldown_cleared(payload)
            await self._invoke(self.on_cooldown_cleared, cleared)
            if changed:
                await self._invoke(self.on_state_changed, new_state)
            return None

        if ev_type in ("heartbeat", "pong"):
            await self._invoke(self.on_heartbeat, payload)
            return None

        if ev_type in ("auth_revoked", "auth_error"):
            code = int(payload.get("code", 4003 if ev_type == "auth_revoked" else 4001) or 4003)
            msg = str(payload.get("message") or "WIRE authentication rejected/revoked.")
            err = WireAuthError(msg, code=code)
            self._last_error = err
            self.state.set_fatal_error(err)
            self._ready_event.set()
            await self._invoke(self.on_auth_error, err)
            return "stop_auth"

        if ev_type == "connection_limit_exceeded":
            err_cap = WireConnectionLimitError(
                str(payload.get("message") or "Concurrent connection limit exceeded."),
                code=int(payload.get("code", 4009) or 4009),
                plan=payload.get("plan"),
                max_connections=payload.get("max_connections") or payload.get("max_ws_connections"),
                active_connections=payload.get("active_connections"),
            )
            self._last_error = err_cap
            self.state.set_connected(False)
            await self._invoke(self.on_connection_limit, err_cap)
            if self.stop_on_connection_limit:
                self.state.set_fatal_error(err_cap)
                self._ready_event.set()
            return "stop_cap"

        logger.debug("Ignoring unknown WIRE frame type: %s", ev_type)
        return None

    # ------------------------------------------------------------------
    # WebSocket Runner (/v1/ws)
    # ------------------------------------------------------------------
    async def run_ws(self) -> None:
        """Connect to `WS /v1/ws` with exponential backoff + jitter reconnect."""
        if _ws_connect is None:
            raise RuntimeError(
                "The 'websockets' package is required for WS transport. "
                "Install it (`pip install websockets`) or use transport='sse'."
            )

        self._stop_event.clear()
        hdr_kwarg = _ws_connect_headers_kwarg()
        attempt = 0

        while not self._stop_event.is_set():
            attempt += 1
            ws_kwargs: Dict[str, Any] = {
                hdr_kwarg: dict(self._headers),
                "ping_interval": self.ws_ping_interval,
                "ping_timeout": self.ws_ping_timeout,
                "close_timeout": 5.0,
            }
            should_stop = False
            custom_delay: Optional[float] = None
            was_connected = False

            try:
                async with _ws_connect(self.ws_url, **ws_kwargs) as ws:
                    attempt = 0
                    was_connected = True
                    ping_task = asyncio.create_task(self._ws_app_ping_loop(ws))
                    try:
                        while not self._stop_event.is_set():
                            recv_task = asyncio.create_task(ws.recv())
                            stop_task = asyncio.create_task(self._stop_event.wait())
                            try:
                                done, pending = await asyncio.wait(
                                    {recv_task, stop_task},
                                    return_when=asyncio.FIRST_COMPLETED,
                                )
                            except asyncio.CancelledError:
                                for t in (recv_task, stop_task):
                                    if not t.done():
                                        t.cancel()
                                    try:
                                        await t
                                    except (asyncio.CancelledError, Exception):
                                        pass
                                raise

                            for p in pending:
                                p.cancel()
                                try:
                                    await p
                                except (asyncio.CancelledError, Exception):
                                    pass

                            if stop_task in done:
                                if recv_task in done:
                                    try:
                                        recv_task.exception()
                                    except (asyncio.CancelledError, Exception):
                                        pass
                                try:
                                    await ws.close(code=1000, reason="client_shutdown")
                                except Exception:
                                    pass
                                should_stop = True
                                break

                            raw_msg = recv_task.result()
                            if isinstance(raw_msg, bytes):
                                raw_msg = raw_msg.decode("utf-8", errors="replace")
                            try:
                                frame = json.loads(raw_msg)
                            except json.JSONDecodeError:
                                continue

                            if isinstance(frame, dict):
                                directive = await self._handle_wire_frame(frame)
                                if directive == "stop_auth":
                                    should_stop = True
                                    break
                                if directive == "stop_cap" and self.stop_on_connection_limit:
                                    should_stop = True
                                    break
                    finally:
                        ping_task.cancel()
                        try:
                            await ping_task
                        except (asyncio.CancelledError, Exception):
                            pass

            except ConnectionClosed as exc:
                rcvd = getattr(exc, "rcvd", None)
                close_code = rcvd.code if rcvd is not None else getattr(exc, "code", None)
                reason = (
                    (rcvd.reason or "")
                    if rcvd is not None
                    else (getattr(exc, "reason", "") or "")
                )
                if close_code in (4001, 4003, 1008):
                    if not isinstance(self._last_error, WireAuthError):
                        err = WireAuthError(
                            reason or f"WebSocket closed with auth code {close_code}.",
                            code=int(close_code),
                        )
                        self._last_error = err
                        self.state.set_fatal_error(err)
                        self._ready_event.set()
                        await self._invoke(self.on_auth_error, err)
                    should_stop = True
                elif close_code == 4009:
                    if not isinstance(self._last_error, WireConnectionLimitError):
                        err_cap = WireConnectionLimitError(
                            reason or "Concurrent connection limit exceeded (4009).",
                            code=4009,
                        )
                        self._last_error = err_cap
                        await self._invoke(self.on_connection_limit, err_cap)
                    if self.stop_on_connection_limit:
                        self.state.set_fatal_error(self._last_error)
                        self._ready_event.set()
                        should_stop = True
            except InvalidStatus as exc:
                response = getattr(exc, "response", None)
                status_code = getattr(response, "status_code", 0)
                headers = getattr(response, "headers", None) or {}
                if status_code in (401, 403):
                    err = WireAuthError(
                        f"WebSocket handshake rejected (HTTP {status_code}).",
                        code=4003 if status_code == 403 else 401,
                    )
                    self._last_error = err
                    self.state.set_fatal_error(err)
                    self._ready_event.set()
                    await self._invoke(self.on_auth_error, err)
                    should_stop = True
                elif status_code == 429:
                    wire_err_code = str(
                        headers.get("x-wire-error-code")
                        or headers.get("X-WIRE-Error-Code")
                        or ""
                    ).strip()
                    if wire_err_code == "4009":
                        err_cap = WireConnectionLimitError(
                            "Concurrent connection limit exceeded (4009).",
                            code=4009,
                        )
                        self._last_error = err_cap
                        await self._invoke(self.on_connection_limit, err_cap)
                        if self.stop_on_connection_limit:
                            self.state.set_fatal_error(err_cap)
                            self._ready_event.set()
                            should_stop = True
                    else:
                        retry_hdr = headers.get("retry-after") or headers.get("Retry-After")
                        custom_delay = float(_parse_retry_after(retry_hdr))
            except asyncio.CancelledError:
                self.state.set_connected(False)
                raise
            except (WebSocketException, OSError, Exception) as exc:
                logger.warning("WIRE WS connection error: %s", exc)
            finally:
                if self.state.is_connected or was_connected:
                    self.state.set_connected(False)
                    await self._invoke(self.on_disconnected, self._last_error)

            if should_stop or self._stop_event.is_set():
                break

            delay = (
                custom_delay
                if custom_delay is not None
                else _compute_backoff(
                    attempt,
                    base_delay=self.reconnect_base_delay,
                    max_delay=self.reconnect_max_delay,
                )
            )
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    async def _ws_app_ping_loop(self, ws: Any) -> None:
        """Application-level text 'ping' keepalive (server replies {'type':'pong'})."""
        while not self._stop_event.is_set():
            await asyncio.sleep(self.ws_ping_interval)
            try:
                await ws.send("ping")
            except Exception:
                return

    # ------------------------------------------------------------------
    # SSE Runner (/v1/stream)
    # ------------------------------------------------------------------
    async def run_sse(self) -> None:
        """Connect to `GET /v1/stream` (SSE) with exponential backoff + jitter reconnect."""
        self._stop_event.clear()
        attempt = 0

        stream_timeout = httpx.Timeout(
            connect=self.rest_timeout,
            read=self.sse_read_timeout,
            write=self.rest_timeout,
            pool=self.rest_timeout,
        )

        while not self._stop_event.is_set():
            attempt += 1
            should_stop = False
            custom_delay: Optional[float] = None
            was_connected = False

            try:
                headers = {
                    **self._headers,
                    "Accept": "text/event-stream",
                    "Cache-Control": "no-cache",
                }
                async with httpx.AsyncClient(timeout=stream_timeout) as sse_client:
                    async with sse_client.stream("GET", self.sse_url, headers=headers) as resp:
                        if resp.status_code != 200:
                            await resp.aread()
                            err = _parse_http_error(resp)
                            self._last_error = err
                            if isinstance(err, WireAuthError):
                                self.state.set_fatal_error(err)
                                self._ready_event.set()
                                await self._invoke(self.on_auth_error, err)
                                should_stop = True
                            elif isinstance(err, WireConnectionLimitError):
                                await self._invoke(self.on_connection_limit, err)
                                if self.stop_on_connection_limit:
                                    self.state.set_fatal_error(err)
                                    self._ready_event.set()
                                    should_stop = True
                            elif isinstance(err, WireRateLimitError):
                                custom_delay = float(err.retry_after)
                        else:
                            attempt = 0
                            was_connected = True
                            event_name: Optional[str] = None
                            data_lines: List[str] = []
                            line_iter = resp.aiter_lines()
                            try:
                                while not self._stop_event.is_set():
                                    next_task = asyncio.create_task(line_iter.__anext__())
                                    stop_task = asyncio.create_task(self._stop_event.wait())
                                    try:
                                        done, pending = await asyncio.wait(
                                            {next_task, stop_task},
                                            return_when=asyncio.FIRST_COMPLETED,
                                        )
                                    except asyncio.CancelledError:
                                        for t in (next_task, stop_task):
                                            if not t.done():
                                                t.cancel()
                                            try:
                                                await t
                                            except (asyncio.CancelledError, StopAsyncIteration, Exception):
                                                pass
                                        raise

                                    for p in pending:
                                        p.cancel()
                                        try:
                                            await p
                                        except (asyncio.CancelledError, StopAsyncIteration, Exception):
                                            pass

                                    if stop_task in done:
                                        if next_task in done:
                                            try:
                                                next_task.exception()
                                            except (asyncio.CancelledError, StopAsyncIteration, Exception):
                                                pass
                                        should_stop = True
                                        break

                                    try:
                                        line = next_task.result()
                                    except StopAsyncIteration:
                                        break

                                    if line == "":
                                        if data_lines:
                                            raw_data = "\n".join(data_lines)
                                            data_lines.clear()
                                            ev_hint = event_name
                                            event_name = None
                                            try:
                                                frame = json.loads(raw_data)
                                            except json.JSONDecodeError:
                                                continue
                                            if isinstance(frame, dict):
                                                if ev_hint and "type" not in frame:
                                                    frame["type"] = ev_hint
                                                directive = await self._handle_wire_frame(frame)
                                                if directive == "stop_auth":
                                                    should_stop = True
                                                    break
                                                if directive == "stop_cap" and self.stop_on_connection_limit:
                                                    should_stop = True
                                                    break
                                        else:
                                            event_name = None
                                        continue

                                    if line.startswith(":"):
                                        continue
                                    if line.startswith("event:"):
                                        event_name = line[6:].strip()
                                    elif line.startswith("data:"):
                                        data_lines.append(line[5:].lstrip())
                            finally:
                                try:
                                    await line_iter.aclose()
                                except (asyncio.CancelledError, Exception):
                                    pass
            except asyncio.CancelledError:
                self.state.set_connected(False)
                raise
            except (httpx.HTTPError, OSError, Exception) as exc:
                logger.warning("WIRE SSE connection error: %s", exc)
            finally:
                if self.state.is_connected or was_connected:
                    self.state.set_connected(False)
                    await self._invoke(self.on_disconnected, self._last_error)

            if should_stop or self._stop_event.is_set():
                break

            delay = (
                custom_delay
                if custom_delay is not None
                else _compute_backoff(
                    attempt,
                    base_delay=self.reconnect_base_delay,
                    max_delay=self.reconnect_max_delay,
                )
            )
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    # ------------------------------------------------------------------
    # Managed Background Lifecycle
    # ------------------------------------------------------------------
    def start(self, *, transport: TransportMode = "ws") -> asyncio.Task[None]:
        """Start the WS or SSE listener as a background asyncio task."""
        if self._task is not None and not self._task.done():
            return self._task
        self._stop_event.clear()
        self._ready_event.clear()
        self._last_error = None
        if transport == "sse":
            self._task = asyncio.create_task(self.run_sse(), name="wire-sse-client")
        elif transport == "ws":
            self._task = asyncio.create_task(self.run_ws(), name="wire-ws-client")
        else:
            raise ValueError("transport must be 'ws' or 'sse'")
        return self._task

    async def wait_until_ready(self, timeout: float = 10.0) -> bool:
        """Wait until initial `state_snapshot` is received (or fatal error occurs)."""
        try:
            await asyncio.wait_for(self._ready_event.wait(), timeout=timeout)
            return self.state.is_hydrated
        except asyncio.TimeoutError:
            return False

    async def stop(self) -> None:
        """Stop the background streaming task cleanly."""
        self._stop_event.set()
        if self._task is not None:
            if not self._task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(self._task), timeout=1.5)
                except asyncio.TimeoutError:
                    self._task.cancel()
                    try:
                        await self._task
                    except (asyncio.CancelledError, Exception):
                        pass
                except (asyncio.CancelledError, Exception):
                    pass
            self._task = None
        self.state.set_connected(False)


# ------------------------------------------------------------------------------
# Synchronous WIRE Client (REST + Managed Background WS/SSE Thread)
# ------------------------------------------------------------------------------
class WireClient:
    """
    Synchronous WIRE — Macro Sentiment Shield subscriber client for scripts,
    trading bots, and non-async execution frameworks.

    - `get_status()`, `get_logs()`, and `get_lockouts()` use synchronous `httpx.Client`.
    - `start(transport="ws"|"sse")` spawns a lightweight daemon thread running
      `AsyncWireClient`, keeping `is_trading_safe()`, `is_paused`, and
      `shield_paused` O(1) and thread-safe.
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        ws_url: Optional[str] = None,
        sse_url: Optional[str] = None,
        fail_mode: FailMode = "open",
        auth_header: AuthHeaderMode = "bearer",
        reconnect_base_delay: float = 1.0,
        reconnect_max_delay: float = 30.0,
        ws_ping_interval: float = 20.0,
        ws_ping_timeout: float = 10.0,
        sse_read_timeout: float = 45.0,
        rest_timeout: float = 10.0,
        stop_on_connection_limit: bool = True,
        on_connected: Optional[Callable[[ConnectionInfo], None]] = None,
        on_disconnected: Optional[Callable[[Optional[WireError]], None]] = None,
        on_state_changed: Optional[Callable[[WireState], None]] = None,
        on_macro_event: Optional[Callable[[MacroEvent], None]] = None,
        on_shock_alert: Optional[Callable[[MacroEvent], None]] = None,
        on_cooldown_cleared: Optional[Callable[[CooldownCleared], None]] = None,
        on_heartbeat: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_auth_error: Optional[Callable[[WireAuthError], None]] = None,
        on_connection_limit: Optional[Callable[[WireConnectionLimitError], None]] = None,
    ) -> None:
        self._api_key = api_key
        self.base_url = _normalize_http_base(base_url)
        self.ws_url = (
            _normalize_ws_url(ws_url)
            if ws_url is not None
            else _derive_ws_url(self.base_url, "/v1/ws")
        )
        self.sse_url = (
            _normalize_sse_url(sse_url)
            if sse_url is not None
            else f"{self.base_url}/v1/stream"
        )
        self._headers = _build_auth_headers(api_key, auth_header)
        self.fail_mode: FailMode = fail_mode
        self.rest_timeout = max(1.0, float(rest_timeout))

        self._async_kwargs: Dict[str, Any] = {
            "base_url": self.base_url,
            "ws_url": self.ws_url,
            "sse_url": self.sse_url,
            "fail_mode": fail_mode,
            "auth_header": auth_header,
            "reconnect_base_delay": reconnect_base_delay,
            "reconnect_max_delay": reconnect_max_delay,
            "ws_ping_interval": ws_ping_interval,
            "ws_ping_timeout": ws_ping_timeout,
            "sse_read_timeout": sse_read_timeout,
            "rest_timeout": rest_timeout,
            "stop_on_connection_limit": stop_on_connection_limit,
            "on_connected": on_connected,
            "on_disconnected": on_disconnected,
            "on_state_changed": on_state_changed,
            "on_macro_event": on_macro_event,
            "on_shock_alert": on_shock_alert,
            "on_cooldown_cleared": on_cooldown_cleared,
            "on_heartbeat": on_heartbeat,
            "on_auth_error": on_auth_error,
            "on_connection_limit": on_connection_limit,
        }

        self._http = httpx.Client(
            base_url=self.base_url,
            headers=self._headers,
            timeout=httpx.Timeout(self.rest_timeout),
        )
        self.state = WireStateTracker(fail_mode=fail_mode)
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._async_client: Optional[AsyncWireClient] = None
        self._ready_thread_event = threading.Event()
        self._lock = threading.Lock()
        self._last_error: Optional[WireError] = None

    def __repr__(self) -> str:
        return (
            f"WireClient(base_url={self.base_url!r}, ws_url={self.ws_url!r}, "
            f"fail_mode={self.fail_mode!r}, connected={self.is_connected})"
        )

    @property
    def is_connected(self) -> bool:
        return self.state.is_connected

    @property
    def is_paused(self) -> bool:
        return self.state.is_paused

    @property
    def shield_paused(self) -> bool:
        return self.state.shield_paused

    @property
    def paused_until(self) -> Optional[str]:
        return self.state.paused_until

    @property
    def last_error(self) -> Optional[WireError]:
        ac = self._async_client
        if ac is not None and ac.last_error is not None:
            return ac.last_error
        return self._last_error or self.state.fatal_error

    def is_trading_safe(self) -> bool:
        """O(1) local gate check honoring cooldown timer, soft bypass pause, and `fail_mode`."""
        return self.state.is_trading_safe()

    def get_cached_state(self) -> WireState:
        return self.state.get_state()

    def get_status(self, *, retry_on_429: bool = False) -> WireState:
        """Synchronous `GET /v1/status` check."""
        for attempt in range(2):
            resp = self._http.get("/v1/status")
            if resp.status_code == 200:
                payload = resp.json()
                self.state.apply_state_snapshot(payload)
                return WireState.from_dict(payload)
            err = _parse_http_error(resp)
            if isinstance(err, WireRateLimitError) and retry_on_429 and attempt == 0:
                time.sleep(min(err.retry_after, 60))
                continue
            if isinstance(err, WireAuthError):
                self._last_error = err
                self.state.set_fatal_error(err)
                cb = self._async_kwargs.get("on_auth_error")
                if cb:
                    cb(err)
            raise err
        raise WireError("Unexpected status retry termination")  # pragma: no cover

    def get_logs(
        self,
        limit: int = 20,
        *,
        status: Optional[str] = None,
        retry_on_429: bool = False,
    ) -> LogsResponse:
        """Synchronous `GET /v1/logs?limit=N` fetch with optional `status` filter."""
        bounded = max(1, min(500, int(limit)))
        params: Dict[str, Any] = {"limit": bounded}
        if status:
            params["status"] = str(status).strip()
        for attempt in range(2):
            resp = self._http.get("/v1/logs", params=params)
            if resp.status_code == 200:
                return LogsResponse.from_dict(resp.json())
            err = _parse_http_error(resp)
            if isinstance(err, WireRateLimitError) and retry_on_429 and attempt == 0:
                time.sleep(min(err.retry_after, 60))
                continue
            if isinstance(err, WireAuthError):
                self._last_error = err
                self.state.set_fatal_error(err)
                cb = self._async_kwargs.get("on_auth_error")
                if cb:
                    cb(err)
            raise err
        raise WireError("Unexpected logs retry termination")  # pragma: no cover

    def get_lockouts(
        self,
        limit: int = 10,
        *,
        retry_on_429: bool = False,
    ) -> List[LogEntry]:
        """
        Synchronous fetch of recent `RED_LOCKOUT` events via
        `GET /v1/logs?status=RED_LOCKOUT&limit=<limit>`.

        Includes graceful client-side fallback for `v3.1.0` servers (filters returned
        events to `status == "RED_LOCKOUT"` or `shock_alert is True` and slices to `limit`).
        """
        bounded = max(1, min(500, int(limit)))
        logs_resp = self.get_logs(
            limit=bounded,
            status="RED_LOCKOUT",
            retry_on_429=retry_on_429,
        )
        return _filter_lockouts(logs_resp.events, bounded)

    def start(self, *, transport: TransportMode = "ws") -> None:
        """Start the background WS or SSE streaming thread (idempotent)."""
        if transport not in ("ws", "sse"):
            raise ValueError("transport must be 'ws' or 'sse'")
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._ready_thread_event.clear()
            started_event = threading.Event()

            def _runner() -> None:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                ac = AsyncWireClient(self._api_key, **self._async_kwargs)
                # Share the same WireStateTracker so REST and streaming stay unified
                ac.state = self.state
                orig_state_cb = ac.on_state_changed
                orig_auth_cb = ac.on_auth_error
                orig_cap_cb = ac.on_connection_limit

                async def _wrap_state(st: WireState) -> None:
                    self._ready_thread_event.set()
                    if orig_state_cb:
                        res = orig_state_cb(st)
                        if inspect.isawaitable(res):
                            await res

                async def _wrap_auth(err: WireAuthError) -> None:
                    self._last_error = err
                    self._ready_thread_event.set()
                    if orig_auth_cb:
                        res = orig_auth_cb(err)
                        if inspect.isawaitable(res):
                            await res

                async def _wrap_cap(err: WireConnectionLimitError) -> None:
                    self._last_error = err
                    if ac.stop_on_connection_limit:
                        self._ready_thread_event.set()
                    if orig_cap_cb:
                        res = orig_cap_cb(err)
                        if inspect.isawaitable(res):
                            await res

                ac.on_state_changed = _wrap_state
                ac.on_auth_error = _wrap_auth
                ac.on_connection_limit = _wrap_cap

                async def _run_managed() -> None:
                    task = ac.start(transport=transport)
                    with self._lock:
                        self._loop = loop
                        self._async_client = ac
                    started_event.set()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass

                try:
                    loop.run_until_complete(_run_managed())
                except Exception as exc:
                    logger.warning("WIRE sync background runner exited: %s", exc)
                finally:
                    started_event.set()
                    self._ready_thread_event.set()
                    try:
                        loop.run_until_complete(ac.aclose())
                    except Exception:
                        pass
                    try:
                        loop.run_until_complete(loop.shutdown_asyncgens())
                    except Exception:
                        pass
                    pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                    for t in pending:
                        t.cancel()
                    if pending:
                        try:
                            loop.run_until_complete(
                                asyncio.gather(*pending, return_exceptions=True)
                            )
                        except Exception:
                            pass
                    loop.close()

            self._thread = threading.Thread(
                target=_runner, name=f"wire-{transport}-thread", daemon=True
            )
            self._thread.start()
        started_event.wait(timeout=1.0)

    def wait_until_ready(self, timeout: float = 10.0) -> bool:
        """Block until the background stream hydrates `state_snapshot` (or errors)."""
        self._ready_thread_event.wait(timeout=timeout)
        return self.state.is_hydrated

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the background streaming thread cleanly."""
        with self._lock:
            loop = self._loop
            ac = self._async_client
            thread = self._thread
        if loop is not None and ac is not None and not loop.is_closed():
            try:
                fut = asyncio.run_coroutine_threadsafe(ac.stop(), loop)
                fut.result(timeout=min(timeout, 3.0))
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        with self._lock:
            self._thread = None
            self._loop = None
            self._async_client = None
        self.state.set_connected(False)

    def close(self) -> None:
        self.stop()
        if not self._http.is_closed:
            self._http.close()

    def __enter__(self) -> "WireClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
