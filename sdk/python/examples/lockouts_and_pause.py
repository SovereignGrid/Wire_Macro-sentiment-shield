"""WIRE — Macro Sentiment Shield: Recent lockouts and shield pause inspection."""

from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY") as wire:
    status = wire.get_status()
    lockouts = wire.get_lockouts(limit=10)
    print(f"status={status.status} safe={wire.is_trading_safe()} paused={wire.is_paused} paused_until={wire.paused_until} recent_lockouts={len(lockouts)}")
