"""
WIRE — Macro Sentiment Shield & Circuit-Breaker API (Python SDK)

Public exports for both package imports and direct module usage.
"""

try:
    from .wire_client import (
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
        WireError,
        WireRateLimitError,
        WireState,
        WireStateTracker,
        __version__,
    )
except ImportError:
    from wire_client import (  # type: ignore[no-redef]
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
        WireError,
        WireRateLimitError,
        WireState,
        WireStateTracker,
        __version__,
    )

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
