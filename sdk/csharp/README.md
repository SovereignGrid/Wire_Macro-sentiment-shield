# WIRE — Macro Sentiment Shield & Circuit-Breaker API (C# / .NET & NinjaTrader 8 SDK)

Zero-external-dependency C# / .NET subscriber SDK for **WIRE — Macro Sentiment Shield & Circuit-Breaker API**, compatible with **`.NET Standard 2.0`**, **`.NET Framework 4.8+`**, and **`.NET 6–8+`**, with a production **NinjaTrader 8** shared-session bridge, live chart HUD badge, sample strategy, and on-demand Add-On zip builder.

## Package Layout

| File | Target | Purpose |
|---|---|---|
| `WireClient.cs` | `.NET Standard 2.0` / `.NET 4.8+` / `.NET 6–8+` | Core zero-dependency client (WS, SSE, REST, built-in RFC 8259 JSON parser, TLS 1.2+, keepalive watchdog, backoff + jitter, `ShieldPaused` soft bypass, `GetLockoutsAsync`). |
| `WireClient.csproj` | `.NET Standard 2.0` | Clean zero-NuGet project file compiling `WireClient.cs` (excludes NT8-only files) for `dotnet build` and cross-platform .NET bots. |
| `WireNT8Bridge.cs` | NinjaTrader 8 (`AddOns`) | Thread-safe, reference-counted shared `WireClient` session across all NT8 charts, indicators, and strategies (protects Standard `1` / Pro `3` / Firm `5` WS cap). |
| `WireStatusHUD.cs` | NinjaTrader 8 (`Indicators`) | Live chart HUD badge branded **`WIRE — Macro Sentiment Shield`** (`GREEN`, `LOCKOUT` + countdown/trigger/headline, `PAUSED`, `OFFLINE`, `AUTH ERROR`). |
| `WireSampleStrategy.cs` | NinjaTrader 8 (`Strategies`) | Drop-in NinjaTrader 8 strategy demonstrating `WireNT8Bridge` lifecycle, O(1) `WireNT8Bridge.IsTradingSafe` gating, optional flatten-on-shock, and `ShieldPaused` awareness. |
| `build_nt8_zip.py` | Python 3 (stdlib) | Builds import-ready `WIRE_NinjaTrader8_AddOn.zip` on demand (`Info.xml`, `manifest.xml`, and `bin/Custom/{AddOns,Indicators,Strategies}/`). |

## Core Protocol & Safety Highlights

- **Default Endpoints:** `wss://wire.sovereigngrid.app/v1/ws` (WebSocket) and `https://wire.sovereigngrid.app` (REST & SSE `/v1/stream`). Fully configurable via `WireClientOptions.BaseUrl` / `WireClientOptions.WebSocketUrl` for local or staging testing.
- **Zero External Dependencies:** Built-in RFC 8259 JSON parser (`WireJson`) handles escaped strings, booleans, numbers, `matched_triggers` arrays, and `/v1/logs` `events` arrays — no `Newtonsoft.Json` or `System.Text.Json` required.
- **TLS 1.2+ Enforcement:** Safely enables `SecurityProtocolType.Tls12` on `.NET Framework 4.8` while remaining a clean no-op on `.NET 6–8+`.
- **Header-Only Authentication:** Sends `Authorization: Bearer wire_live_YOUR_API_KEY` (default) or `X-API-Key: wire_live_YOUR_API_KEY` (`WireAuthHeaderMode.XApiKey`). API keys are never placed in query strings.
- **Immediate State Hydration & Lifecycle Events:**
  - Hydrates immediately on `state_snapshot` upon connect/reconnect.
  - Typed events: `OnShockAlert`, `OnStateChanged`, `OnCooldownCleared`, `OnAuthError` (plus `OnConnected`, `OnDisconnected`, `OnMacroEvent`, `OnConnectionLimitExceeded`).
- **Soft Bypass (`shield_paused`) Support:**
  - `ShieldPaused` (`bool`) and `PausedUntil` (`string`) are surfaced on `WireClient`, `WireStateSnapshot` (including computed `EffectiveStatus`), `WireMacroEvent`, `WireCooldownClearedEvent`, and `WireNT8Bridge`.
  - When `shield_paused: true` (even during an active `RED_LOCKOUT`), **`IsTradingSafe` remains `true`** so strategies stay live during scheduled pause windows while HUDs display **`PAUSED`**.
- **Resilience & Error Handling:**
  - `WireFailMode.Open` (default) or `WireFailMode.Closed`.
  - Exponential backoff + jitter and ping/pong keepalive watchdog.
  - Stops reconnect cleanly on fatal auth codes (`4001`, `4003`, `1008`) and concurrent session cap (`4009`, Standard: `1`, Pro: `3`, Firm: `5`), and parses HTTP `429 Retry-After` headers.
- **Recent Lockouts Helper (`GetLockoutsAsync`):**
  - `GetLockoutsAsync(int limit = 10, CancellationToken ct = default)` queries `GET /v1/logs?status=RED_LOCKOUT&limit={limit}` (backed by persistent SQLite `lockout_history` on WIRE `v3.2.0+`, populating `Id`, `TriggerFamily`, and `SourceDomain` on `WireLogEntry`) and applies graceful client-side filtering (`Status == "RED_LOCKOUT"` or `ShockAlert == true`) + slicing to `limit` for full backward compatibility with `v3.1.0` servers.

---

## Quick Start (Standalone .NET 6–8 / `.NET Standard 2.0`)

```csharp
using System;
using System.Threading.Tasks;
using WireSdk;

public static class Program
{
    public static async Task Main()
    {
        var options = new WireClientOptions
        {
            ApiKey = Environment.GetEnvironmentVariable("WIRE_API_KEY") ?? "wire_live_YOUR_API_KEY",
            BaseUrl = "https://wire.sovereigngrid.app",
            FailMode = WireFailMode.Closed,
            Transport = WireTransport.WebSocket // or WireTransport.ServerSentEvents
        };

        using (var client = new WireClient(options))
        {
            client.OnShockAlert += (s, ev) =>
                Console.WriteLine($"[WIRE SHOCK] {ev.CooldownSeconds}s | Paused={ev.ShieldPaused} | {ev.Headline}");
            client.OnStateChanged += (s, snap) =>
                Console.WriteLine($"[WIRE STATE] Safe={snap.TradingAllowed} | Paused={snap.ShieldPaused} | Status={client.CurrentStatus}");
            client.OnCooldownCleared += (s, cl) =>
                Console.WriteLine($"[WIRE CLEAR] Cooldown cleared ({cl.Reason}).");
            client.OnAuthError += (s, err) =>
                Console.WriteLine($"[WIRE AUTH/CAP {err.Code}] {err.Message}");

            client.Start();
            client.WaitUntilReady(5000);

            if (client.IsTradingSafe)
            {
                Console.WriteLine(client.ShieldPaused
                    ? $"WIRE PAUSED (until {client.PausedUntil}) — soft bypass active"
                    : "WIRE GREEN — safe to trade");
            }

            WireLogEntry[] recentLockouts = await client.GetLockoutsAsync(10);
            Console.WriteLine($"Recent lockouts: {recentLockouts.Length}");
        }
    }
}
```

---

## Platform Integration Guides

### 1. NinjaTrader 8 (3-Click Zip Import + Live `WireStatusHUD`)

#### Build the Importable Zip Archive
Generate `WIRE_NinjaTrader8_AddOn.zip` on demand using Python 3 (stdlib only):

```bash
python3 sdk/csharp/build_nt8_zip.py --output dist/WIRE_NinjaTrader8_AddOn.zip
```

#### 3-Click Import in NinjaTrader 8
1. Open NinjaTrader 8 Control Center -> **Tools -> Import -> NinjaScript Add-On...**
2. Select `WIRE_NinjaTrader8_AddOn.zip` and confirm import.
3. Open **NinjaScript Editor** and press **F5** to verify a clean compile.

*(Manual alternative: copy `WireClient.cs` and `WireNT8Bridge.cs` to `Documents\NinjaTrader 8\bin\Custom\AddOns\`, `WireStatusHUD.cs` to `Indicators\`, and `WireSampleStrategy.cs` to `Strategies\`, then press **F5**.)*

#### Configure Your API Key
Set a Windows User Environment Variable `WIRE_API_KEY=wire_live_YOUR_API_KEY` (recommended — never hardcode real keys in strategy code), or paste it into the `WireApiKey` property on `WireStatusHUD` / `WireSampleStrategy`.

#### Add `WireStatusHUD` to Any Chart
Attach **`WireStatusHUD`** from the NinjaTrader 8 Indicators list. The corner badge branded **`WIRE — Macro Sentiment Shield`** displays live state transitions:
- **`GREEN`** — Connected & safe to trade, with live directional bias and headline preview.
- **`LOCKOUT`** — Active `RED_LOCKOUT` with ticking countdown (`MM:SS`), matched trigger(s), and headline.
- **`PAUSED`** — Soft bypass active (`IsTradingSafe == true`) with `PausedUntil` timestamp.
- **`OFFLINE`** / **`AUTH ERROR`** — Connection lost (shows `FailOpen`/`FailClosed`) or fatal auth/session cap code (`4001`, `4003`, `4009`).

#### Gate Any NT8 Strategy in 3 Lines
All charts, HUDs, and strategies share **1 WebSocket connection** via `WireNT8Bridge`:

```csharp
// In State.DataLoaded:
WireNT8Bridge.Acquire(apiKey, "https://wire.sovereigngrid.app", WireFailMode.Open);

// In OnBarUpdate():
if (!WireNT8Bridge.IsTradingSafe) return;

// In State.Terminated:
WireNT8Bridge.Release();
```

---

### 2. cTrader (cBot — `.NET 6+` / `.NET Standard 2.0`)

Reference `WireClient.csproj` (or copy `WireClient.cs` into your cBot project) and gate entries inside `OnBar()` / `OnTick()`:

```csharp
using cAlgo.API;
using WireSdk;

[Robot(AccessRights = AccessRights.Internet)]
public class WireGatedCbot : Robot
{
    [Parameter("WIRE API Key", DefaultValue = "wire_live_YOUR_API_KEY")]
    public string WireApiKey { get; set; }

    private WireClient _wire;

    protected override void OnStart()
    {
        _wire = new WireClient(WireApiKey, "https://wire.sovereigngrid.app", WireFailMode.Open);
        _wire.OnShockAlert += (s, ev) => Print($"[WIRE] Shock {ev.CooldownSeconds}s: {ev.Headline}");
        _wire.Start();
    }

    protected override void OnBar()
    {
        if (!_wire.IsTradingSafe) return;
        // Execute your cBot entry logic here
    }

    protected override void OnStop()
    {
        _wire?.Dispose();
    }
}
```

---

### 3. Quantower (Algo Strategy — `.NET 6 / .NET 8`)

Add `WireClient.csproj` as a project reference (or include `WireClient.cs`) in your Quantower Strategy:

```csharp
using TradingPlatform.BusinessLayer;
using WireSdk;

public class WireQuantowerStrategy : Strategy
{
    [InputParameter("WIRE API Key", 1)]
    public string WireApiKey = "wire_live_YOUR_API_KEY";

    private WireClient _wire;

    protected override void OnRun()
    {
        _wire = new WireClient(WireApiKey, "https://wire.sovereigngrid.app", WireFailMode.Closed);
        _wire.Start();
    }

    private void OnSignal()
    {
        if (!_wire.IsTradingSafe) return;
        // Place Quantower order
    }

    protected override void OnStop()
    {
        _wire?.Dispose();
    }
}
```

---

### 4. MultiCharts .NET (`.NET Framework 4.8+`)

Include `WireClient.cs` in your MultiCharts .NET assembly references (zero NuGet dependencies required):

```csharp
using PowerLanguage.Strategy;
using WireSdk;

public class WireMultiChartsSignal : SignalObject
{
    public string WireApiKey { get; set; } = "wire_live_YOUR_API_KEY";
    private WireClient _wire;

    protected override void StartCalc()
    {
        _wire = new WireClient(WireApiKey, "https://wire.sovereigngrid.app", WireFailMode.Open);
        _wire.Start();
    }

    protected override void CalcBar()
    {
        if (!_wire.IsTradingSafe) return;
        // Generate MultiCharts entry order
    }

    protected override void Destroy()
    {
        _wire?.Dispose();
    }
}
```

---

### 5. QuantConnect (LEAN C# Live Trading — `.NET 6 / .NET 8`)

Include `WireClient.cs` (or reference `WireClient.csproj`) in your LEAN C# algorithm project:

```csharp
using QuantConnect.Algorithm;
using QuantConnect.Data;
using WireSdk;

public class WireQuantConnectAlgorithm : QCAlgorithm
{
    private WireClient _wire;

    public override void Initialize()
    {
        string key = GetParameter("wire-api-key") ?? "wire_live_YOUR_API_KEY";
        _wire = new WireClient(key, "https://wire.sovereigngrid.app", WireFailMode.Open);
        if (LiveMode)
        {
            _wire.Start();
            _wire.WaitUntilReady(5000);
        }
    }

    public override void OnData(Slice data)
    {
        if (LiveMode && !_wire.IsTradingSafe) return;
        // Submit live orders
    }

    public override void OnEndOfAlgorithm()
    {
        _wire?.Dispose();
    }
}
```

---

### 6. Interactive Brokers (IBKR C# TWS API — `.NET 6–8`)

Wrap your `EClientSocket.placeOrder` submission path with a shared `WireClient` instance:

```csharp
using System;
using WireSdk;

public sealed class IbkrWireOrderGate : IDisposable
{
    private readonly WireClient _wire;

    public IbkrWireOrderGate(string apiKey = "wire_live_YOUR_API_KEY")
    {
        _wire = new WireClient(apiKey, "https://wire.sovereigngrid.app", WireFailMode.Closed);
        _wire.OnAuthError += (s, err) => Console.WriteLine($"[WIRE AUTH {err.Code}] {err.Message}");
        _wire.Start();
        _wire.WaitUntilReady(5000);
    }

    public bool CanSubmitOrder()
    {
        return _wire.IsTradingSafe;
    }

    public void Dispose()
    {
        _wire.Dispose();
    }
}
```

---

## Build & Verification (.NET SDK & NinjaTrader 8)

1. **Standalone .NET (`netstandard2.0`):** Run `dotnet build sdk/csharp/WireClient.csproj -c Release` on Windows, macOS, or Linux with the .NET SDK installed to compile `WireSdk.dll` with zero external NuGet dependencies.
2. **NinjaTrader 8 Add-On (Windows):** Run `python3 sdk/csharp/build_nt8_zip.py` to generate `WIRE_NinjaTrader8_AddOn.zip`, import it via **Tools -> Import -> NinjaScript Add-On...**, press **F5** in NinjaScript Editor, and verify `WireStatusHUD` + `WireSampleStrategy` compile and render cleanly.
