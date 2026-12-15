---
name: Bug Report
about: Report a bug in a WIRE SDK, OpenAPI contract, NinjaTrader 8 Add-On, or documentation
title: "[Bug]: "
labels: bug
assignees: ""
---

## Summary
A clear, concise description of the bug.

## Environment
- **SDK / Component:** (e.g., `wire-sdk` Python `3.2.0`, C# / NinjaTrader 8 `WireClient.cs`, Cloudflare Worker, AWS Lambda, n8n/Make, OpenAPI spec)
- **Runtime / OS:** (e.g., Python 3.12 / Linux, NinjaTrader 8.1 / Windows 11, Node.js 22)
- **Transport:** (`WebSocket /v1/ws`, `SSE /v1/stream`, or `REST /v1/status`)
- **Fail Mode:** (`closed` / `open`)

## Steps to Reproduce
1. ...
2. ...
3. ...

## Expected Behavior
What you expected to happen.

## Actual Behavior / Logs
Paste sanitized logs or HTTP/WebSocket status codes (`401`, `4003`, `4009`, `429`, `423`, etc.).

> **Security Reminder:** Never paste real `wire_live_...` API keys, webhook secrets, or broker account numbers in public issues. Always replace keys with `wire_live_YOUR_API_KEY`.
