"""WIRE — Macro Sentiment Shield: 3-line synchronous order-entry gate example."""

from wire_client import WireClient

with WireClient("wire_live_YOUR_API_KEY", fail_mode="closed") as wire:
    wire.start(transport="ws")
    wire.wait_until_ready(timeout=5.0)
    print("Safe to trade:", wire.is_trading_safe(), "| Status:", wire.get_cached_state().status)
