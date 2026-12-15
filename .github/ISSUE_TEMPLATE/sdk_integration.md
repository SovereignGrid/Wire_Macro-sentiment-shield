---
name: SDK Integration Question or Request
about: Request a new platform SDK/relay or ask an integration question (Python, C#/NT8, Cloud, No-Code)
title: "[SDK]: "
labels: question
assignees: ""
---

## Platform / Target Runtime
- [ ] Python (`wire-sdk` — `WireClient` / `AsyncWireClient`)
- [ ] C# / .NET / NinjaTrader 8 (`WireNT8Bridge`, `WireStatusHUD`, `WireSampleStrategy`)
- [ ] Cloud / Serverless (`cloudflare_worker_relay.js`, `aws_lambda_gate.mjs`, `wire_sse_relay.mjs`)
- [ ] No-Code (`n8n_workflow.json`, `make_blueprint.json`)
- [ ] Other platform (specify: e.g., Rust, Go, Sierra Chart, TradingView, QuantConnect)

## Integration Context
Describe your strategy architecture (entry gate vs. exit routing, `fail_mode`, concurrent stream count, or `shield_paused` soft-bypass behavior).

## Question or Feature Request
What are you trying to build or clarify?

> **Security Reminder:** Never paste real `wire_live_...` API keys or broker credentials. Use `wire_live_YOUR_API_KEY`.
