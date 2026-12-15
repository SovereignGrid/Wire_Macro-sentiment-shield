"""WIRE — Macro Sentiment Shield: Async real-time WebSocket stream example."""

import asyncio
from wire_client import AsyncWireClient


async def main() -> None:
    async with AsyncWireClient(
        "wire_live_YOUR_API_KEY",
        fail_mode="open",
        on_shock_alert=lambda ev: print(f"SHOCK LOCKOUT ({ev.cooldown_seconds}s): {ev.headline}"),
        on_cooldown_cleared=lambda cl: print(f"LOCKOUT CLEARED ({cl.reason})"),
        on_auth_error=lambda err: print(f"AUTH ERROR ({err.code}): {err.message}"),
    ) as wire:
        wire.start(transport="ws")
        await wire.wait_until_ready(timeout=5.0)
        print("Hydrated:", wire.get_cached_state().status, "| Safe:", wire.is_trading_safe())


if __name__ == "__main__":
    asyncio.run(main())
