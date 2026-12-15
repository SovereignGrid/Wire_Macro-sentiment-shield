# WIRE — Macro Sentiment Shield & Circuit-Breaker API: NinjaTrader 8 & C#/.NET Install Guide

**Compact Title:** `WIRE — Macro Sentiment Shield`  
**Public Base URL (REST & SSE):** `https://wire.sovereigngrid.app`  
**Public WebSocket URL:** `wss://wire.sovereigngrid.app/v1/ws`  
**Supported Runtimes:** `.NET Standard 2.0` · `.NET Framework 4.8+` (NinjaTrader 8, MultiCharts .NET) · `.NET 6 / .NET 7 / .NET 8+`  
**External Dependencies:** **Zero** (strict C# 7.3, built-in RFC 8259 JSON parser, automatic TLS 1.2+ on `.NET Framework 4.8`)

---

## Overview

This guide walks you through installing and integrating **WIRE — Macro Sentiment Shield & Circuit-Breaker API** into **NinjaTrader 8** (via a 3-click `.zip` Add-On import, live chart HUD badge, and drop-in `OnBarUpdate()` strategy gate) as well as standalone **C# / .NET** trading platforms (**cTrader**, **Quantower**, **MultiCharts .NET**, **QuantConnect LEAN**, and **IBKR C# TWS API**).

### Why Zero-Dependency C# + Reference-Counted NT8 Bridge Matters

1. **Zero NuGet or DLL Conflicts:** [`WireClient.cs`](../sdk/csharp/WireClient.cs) compiles cleanly on `.NET Standard 2.0`, `.NET Framework 4.8+`, and `.NET 6–8+` using strict C# 7.3 and an internal RFC 8259 JSON parser (`WireJson`). You never need to ship `Newtonsoft.Json` or `System.Text.Json` into NinjaTrader 8's `bin\Custom` folder.
2. **One Shared WebSocket Across All NT8 Charts & Strategies (`WireNT8Bridge`):** WIRE enforces anti-sharing concurrency limits across your WebSocket (`/v1/ws`) and SSE (`/v1/stream`) sessions:

| Plan Tier | Shared Concurrent Streams (WS + SSE) | REST Rate Limit (60s Sliding Window) |
| :--- | :--- | :--- |
| **Standard** | `1` concurrent session total | `60` requests / minute |
| **Pro** | `3` concurrent sessions total | `180` requests / minute |
| **Firm** | `5` concurrent sessions total | `300` requests / minute |

In NinjaTrader 8, [`WireNT8Bridge.cs`](../sdk/csharp/WireNT8Bridge.cs) wraps `WireClient` in a thread-safe, reference-counted static singleton (`WireNT8Bridge.Acquire(...)` / `WireNT8Bridge.Release()`). Whether you attach [`WireStatusHUD`](../sdk/csharp/WireStatusHUD.cs) to 6 charts and run 4 automated strategies simultaneously inside one NT8 desktop process, they all share **1 single WebSocket session** — leaving your remaining stream slot(s) free and preventing accidental `4009` connection-cap errors.
3. **O(1) Order-Entry Gate:** Reading `WireNT8Bridge.IsTradingSafe` (or `WireClient.IsTradingSafe`) performs an in-memory lock check with **zero network or disk I/O**, safe to call on every `OnBarUpdate()` or `OnMarketData()` tick.

> **Security Best Practice:** Never hardcode your live API key in `.cs` strategy files you back up or share. All examples below use the placeholder `wire_live_YOUR_API_KEY` and support the Windows User environment variable `WIRE_API_KEY`. Header-only authentication (`Authorization: Bearer ...` or `X-API-Key: ...`) is used automatically — API keys are never sent in URL query strings.

---

## Part 1 — NinjaTrader 8 3-Click Add-On Installation (`WIRE_NinjaTrader8_AddOn.zip`)

### Option A: Obtain or Build `WIRE_NinjaTrader8_AddOn.zip`

- **End-User Subscribers:** Download `WIRE_NinjaTrader8_AddOn.zip` directly from your WIRE subscriber onboarding package and skip to the **3-Click Import** steps below.
- **Developers & Packagers:** Generate a fresh, import-ready archive on demand using Python 3 (standard library only — no `pip` installs required) via [`build_nt8_zip.py`](../sdk/csharp/build_nt8_zip.py):

```bash
# Default output -> sdk/csharp/dist/WIRE_NinjaTrader8_AddOn.zip
python3 sdk/csharp/build_nt8_zip.py

# Or specify a custom output path:
python3 sdk/csharp/build_nt8_zip.py --output dist/WIRE_NinjaTrader8_AddOn.zip
```

The generated `WIRE_NinjaTrader8_AddOn.zip` contains 6 clean entries (excluding `WireClient.csproj` so NT8 compiles the `.cs` sources natively):

| Archive Path | NT8 Category | Exported Type |
| :--- | :--- | :--- |
| `Info.xml` | Metadata | NinjaTrader 8 Add-On export descriptor |
| `manifest.xml` | Metadata | Exported NinjaScript types manifest |
| `bin/Custom/AddOns/WireClient.cs` | AddOn | `WireSdk.WireClient` |
| `bin/Custom/AddOns/WireNT8Bridge.cs` | AddOn | `WireSdk.NinjaTrader8.WireNT8Bridge` |
| `bin/Custom/Indicators/WireStatusHUD.cs` | Indicator | `NinjaTrader.NinjaScript.Indicators.WireStatusHUD` |
| `bin/Custom/Strategies/WireSampleStrategy.cs` | Strategy | `NinjaTrader.NinjaScript.Strategies.WireSampleStrategy` |

### 3-Click Import in NinjaTrader 8

#### Click 1 — Open the NinjaScript Add-On Importer
1. In the NinjaTrader 8 **Control Center**, click **Tools → Import → NinjaScript Add-On...**
2. Browse to `WIRE_NinjaTrader8_AddOn.zip` and click **Open**.

![NinjaTrader 8 Import file picker selecting WIRE_NinjaTrader8_AddOn.zip inside C:\WIRE_Release\](../assets/nt8_1_addon_import_picker.png)

*Figure 1 — NinjaTrader 8 **Tools → Import → NinjaScript Add-On...** file picker selecting `WIRE_NinjaTrader8_AddOn.zip` from a clean local folder.*

#### Click 2 — Confirm the 3rd-Party Add-On Prompt
1. NinjaTrader 8 displays a standard 3rd-party NinjaScript Add-On security notice (and an overwrite prompt if upgrading an existing WIRE Add-On).
2. Click **Yes** (or **OK**) to complete the import. Wait for the **"NinjaTrader successfully imported all scripts"** confirmation message.

![NinjaTrader 8 Import confirmation dialog reading 'NinjaTrader successfully imported all scripts contained in the NinjaScript Archive File.'](../assets/nt8_2_addon_import_success.png)

*Figure 2 — NinjaTrader 8 import confirmation dialog verifying all WIRE scripts contained in `WIRE_NinjaTrader8_AddOn.zip` were imported cleanly.*

#### Click 3 — Verify a Clean Compile (`F5`)
1. From **Control Center**, open **New → NinjaScript Editor**.
2. Press **`F5`** (or click the **Compile** icon in the toolbar).
3. Confirm the NinjaScript Explorer shows:
   - `AddOns` → `WireClient.cs`, `WireNT8Bridge.cs`
   - `Indicators` → `WireStatusHUD.cs`
   - `Strategies` → `WireSampleStrategy.cs`
4. Confirm **zero compile errors** in the bottom status/error panel.

![NinjaScript Editor displaying WireNT8Bridge.cs after F5 compile with AddOns (WireClient, WireNT8Bridge) and Strategies (WireSampleStrategy) visible in NinjaScript Explorer](../assets/nt8_3_ninjascript_editor_f5.png)

*Figure 3 — NinjaScript Editor after a clean `F5` compile showing `WireNT8Bridge.cs` open in the editor pane alongside the visible `AddOns` (`WireClient`, `WireNT8Bridge`) and `Strategies` (`WireSampleStrategy`) imports in NinjaScript Explorer (`Indicators\WireStatusHUD` appears under **Indicators** in Part 2).*

### Manual File Copy Alternative (If You Prefer Not to Use the Zip)

Copy the four `.cs` files from [`sdk/csharp/`](../sdk/csharp/README.md) into your NinjaTrader 8 custom directory and press **`F5`** in NinjaScript Editor:

- `WireClient.cs` and `WireNT8Bridge.cs` → `Documents\NinjaTrader 8\bin\Custom\AddOns\`
- `WireStatusHUD.cs` → `Documents\NinjaTrader 8\bin\Custom\Indicators\`
- `WireSampleStrategy.cs` → `Documents\NinjaTrader 8\bin\Custom\Strategies\`

### Recommended: Set Your `WIRE_API_KEY` Windows User Environment Variable

Both `WireStatusHUD` and `WireSampleStrategy` resolve your key in this order:
1. The `WireApiKey` NinjaScript property (when changed from the default placeholder `wire_live_YOUR_API_KEY`),
2. Otherwise, the Windows environment variable `WIRE_API_KEY`.

Setting `WIRE_API_KEY` once avoids pasting your key into every chart and strategy:

```powershell
# Run in Windows PowerShell (User scope — no admin required)
setx WIRE_API_KEY "wire_live_YOUR_API_KEY"
```

> **Important:** After running `setx`, **fully close and restart NinjaTrader 8** so the NT8 process inherits the new environment variable.

---

## Part 2 — Live Chart Status HUD (`WireStatusHUD.cs`)

[`WireStatusHUD.cs`](../sdk/csharp/WireStatusHUD.cs) renders a live corner status badge branded **`WIRE — Macro Sentiment Shield`** directly on your price panel, updating every second and immediately upon WebSocket push events (`OnConnected`, `OnDisconnected`, `OnStateChanged`, `OnShockAlert`, `OnCooldownCleared`, `OnAuthError`).

### Step-by-Step: Adding `WireStatusHUD` to Any Chart

1. Right-click any live NinjaTrader 8 chart and select **Indicators...** (or press **`Ctrl+I`**).
2. In the **Available** list (top-left), select **`WireStatusHUD`** and click **add**.
3. In the right-hand **Properties** panel, expand the **`WIRE — Macro Sentiment Shield`** group and configure the exact NinjaScript properties defined in [`WireStatusHUD.cs`](../sdk/csharp/WireStatusHUD.cs):

| Property Name | Display Label in NT8 UI | Type & Range | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `WireApiKey` | `WIRE API Key (or WIRE_API_KEY env)` | `string` | `"wire_live_YOUR_API_KEY"` | Leave as default if `WIRE_API_KEY` Windows env var is set, or paste your key here. |
| `WireBaseUrl` | `WIRE Base URL` | `string` | `"https://wire.sovereigngrid.app"` | Automatically derives `wss://wire.sovereigngrid.app/v1/ws`. |
| `FailClosed` | `Fail Closed on Disconnect` | `bool` | `false` | `false` = `WireFailMode.Open` (allow trades if disconnected); `true` = `WireFailMode.Closed` (block trades if disconnected/unhydrated/auth error). |
| `HudPosition` | `HUD Corner Position` | `TextPosition` | `TextPosition.TopRight` | Corner anchor (`TopLeft`, `TopRight`, `BottomLeft`, `BottomRight`, `Center`). |
| `FontSize` | `Font Size` | `int` (`8`–`24`) | `11` | Bold `Consolas` badge font size. |
| `BackgroundOpacity` | `Background Opacity (%)` | `int` (`10`–`100`) | `85` | Semi-transparent badge fill opacity. |
| `ShowHeadline` | `Show Last Headline` | `bool` | `true` | Shows the latest truncated macro headline (up to 58 chars) on `GREEN` and `LOCKOUT` states. |

4. Click **OK**. The **`WIRE — Macro Sentiment Shield`** badge appears in your chosen chart corner as soon as the chart enters `State.Realtime`.

![NinjaTrader 8 Indicators dialog with WireStatusHUD configured and WIRE — Macro Sentiment Shield properties expanded showing placeholder wire_live_YOUR_API_KEY and https://wire.sovereigngrid.app](../assets/nt8_4_indicators_panel_wire_hud.png)

*Figure 4 — NinjaTrader 8 **Indicators** dialog with `WireStatusHUD` added to **Configured** and the **WIRE — Macro Sentiment Shield** property group expanded (`wire_live_YOUR_API_KEY` placeholder and `https://wire.sovereigngrid.app` default).*

### All 5 Live HUD Badge States

Every badge begins with the header line `WIRE — Macro Sentiment Shield`, followed by one of five exact states rendered by `WireStatusHUD.RenderHud()`:

| Badge State | Exact HUD Text Pattern | Badge Colors (BG / Border / Text) | `WireNT8Bridge.IsTradingSafe` | Meaning & Runtime Behavior |
| :--- | :--- | :--- | :--- | :--- |
| **`GREEN`** | `STATUS: GREEN \| Bias: +0.14`<br>*(optional truncated headline)* | `DarkGreen` / `LimeGreen` / `White` | `true` | Connected, hydrated, and clear to trade. Displays live `DirectionalBias` formatted `{0:+0.00;-0.00;0.00}` and optional latest headline. |
| **`LOCKOUT`** | `STATUS: LOCKOUT (04:45 (285s))`<br>`Trigger: emergency, rate hike`<br>*(optional truncated headline)* | `DarkRed` / `Red` / `White` | `false` | Active `RED_LOCKOUT` circuit breaker. Counts down every second (`MM:SS (Ns)`, or `ACTIVE` if `<= 0s`), shows matched trigger keywords (up to 48 chars) and headline. Blocks new entries until cleared or countdown expires. |
| **`PAUSED`** | `STATUS: PAUSED (BYPASS ACTIVE)`<br>`Until: 2026-12-06T14:00:00Z`<br>`Trading: ALLOWED \| Bias: +0.00` | `DarkGoldenrod` / `Gold` / `White` | **`true`** | **Soft bypass active** (`shield_paused: true`). `paused_until` shows the UTC ISO-8601 auto-resume timestamp (omitted if paused indefinitely until manual resume). **`IsTradingSafe` stays `true`** so strategies keep trading while the HUD visibly alerts you that lockout enforcement is bypassed. |
| **`OFFLINE`** | `STATUS: OFFLINE (FailOpen)` **or**<br>`STATUS: OFFLINE (FailClosed - Blocked)`<br>*(plus `Set WireApiKey or WIRE_API_KEY env var` if unconfigured)* | `DimGray` / `Silver` *(FailOpen)* or `OrangeRed` *(FailClosed)* / `White` | Follows `FailClosed` (`true` in FailOpen; `false` in FailClosed) | Disconnected with no active local lockout countdown (`CooldownRemainingSeconds <= 0`), or awaiting a valid API key. Reconnects automatically with exponential backoff + jitter. *(Note: if a brief drop occurs during an active lockout countdown, the HUD remains in `LOCKOUT` and keeps `IsTradingSafe == false` until the countdown finishes.)* |
| **`AUTH ERROR`** | `STATUS: AUTH ERROR (4003)`<br>*(truncated server error detail, up to 54 chars)* | `DarkRed` / `OrangeRed` / `White` | Follows `FailClosed` (`true` in FailOpen; `false` in FailClosed, unless local lockout active) | Fatal authentication rejection (`4001`/`1008` invalid key, `4003` revoked/expired key) or shared session limit exceeded (`4009`). Reconnect loop halts cleanly so NT8 does not hammer the API. |

![NinjaTrader 8 MES MAR27 5-minute chart showing the WireStatusHUD top-right first-run verification badge displaying STATUS: OFFLINE (FailOpen) and prompt to set WireApiKey or WIRE_API_KEY env var](../assets/nt8_5_chart_wire_hud_badge.png)

*Figure 5 — **First-run verification shot:** attaching `WireStatusHUD` with the default `wire_live_YOUR_API_KEY` placeholder renders the exact `STATUS: OFFLINE (FailOpen)` badge (`Set WireApiKey or WIRE_API_KEY env var`) in the top-right corner before you paste your live key (see the state table above for all 5 live HUD colors and text patterns).*

### Shared Bridge Behavior Between `WireStatusHUD` and Strategies

- Both `WireStatusHUD` and any WIRE-gated strategy call `WireNT8Bridge.Acquire(...)` in `State.DataLoaded` and `WireNT8Bridge.Release()` in `State.Terminated`.
- Each active chart indicator or strategy increments `WireNT8Bridge.RefCount` while reusing the **same** underlying `WireClient` WebSocket connection. The connection only closes when the last chart/strategy terminates (`RefCount == 0`).
- **Configuration Consistency Note:** The *first* script to call `WireNT8Bridge.Acquire(...)` constructs the shared `WireClient` with its `ApiKey`, `BaseUrl`, and `FailMode`. Keep `WireBaseUrl` and `FailClosed` consistent across `WireStatusHUD` and all your strategies (and prefer `WIRE_API_KEY` in Windows environment variables so every script uses the exact same key).

---

## Part 3 — Step-by-Step "Where to Insert the Code" Walkthrough (NT8 `OnBarUpdate()`)

You already have a working reference strategy in [`WireSampleStrategy.cs`](../sdk/csharp/WireSampleStrategy.cs). Below is a complete **Before → After** walkthrough showing exactly where to insert WIRE into a realistic existing NinjaTrader 8 strategy (`EmaCrossoverBreakout`) while letting open positions, stops, and profit targets manage cleanly.

### Step 1 — Before (Ungated NinjaTrader 8 Strategy)

Here is a typical NT8 EMA crossover strategy with protective stop-loss, profit target, and an in-trade trailing exit:

```csharp
using System;
using NinjaTrader.Cbi;
using NinjaTrader.NinjaScript;
using NinjaTrader.NinjaScript.Indicators;
using NinjaTrader.NinjaScript.Strategies;

namespace NinjaTrader.NinjaScript.Strategies
{
    public class EmaCrossoverBreakout : Strategy
    {
        private EMA _fastEma;
        private EMA _slowEma;

        protected override void OnStateChange()
        {
            if (State == State.SetDefaults)
            {
                Description = "9/21 EMA crossover strategy.";
                Name = "EmaCrossoverBreakout";
                Calculate = Calculate.OnBarClose;
                EntriesPerDirection = 1;
                EntryHandling = EntryHandling.AllEntries;
                IsOverlay = true;
            }
            else if (State == State.Configure)
            {
                SetStopLoss(CalculationMode.Ticks, 24);
                SetProfitTarget(CalculationMode.Ticks, 48);
            }
            else if (State == State.DataLoaded)
            {
                _fastEma = EMA(9);
                _slowEma = EMA(21);
            }
        }

        protected override void OnBarUpdate()
        {
            if (CurrentBar < 25) return;

            // 1. Manage existing position exits first (e.g., trend-break exit)
            if (Position.MarketPosition == MarketPosition.Long && CrossBelow(_fastEma, _slowEma, 1))
            {
                ExitLong("TrendExitLong");
                return;
            }
            if (Position.MarketPosition == MarketPosition.Short && CrossAbove(_fastEma, _slowEma, 1))
            {
                ExitShort("TrendExitShort");
                return;
            }

            // 2. Evaluate new entries
            if (Position.MarketPosition == MarketPosition.Flat)
            {
                if (CrossAbove(_fastEma, _slowEma, 1) && Close[0] > Open[0])
                {
                    EnterLong(1, "EmaLong");
                }
                else if (CrossBelow(_fastEma, _slowEma, 1) && Close[0] < Open[0])
                {
                    EnterShort(1, "EmaShort");
                }
            }
        }
    }
}
```

### Step 2 — After (Gated with `WireNT8Bridge` — Exact Insert Points)

Insert the four marked `[WIRE]` blocks below (matching [`WireSampleStrategy.cs`](../sdk/csharp/WireSampleStrategy.cs) and [`WireNT8Bridge.cs`](../sdk/csharp/WireNT8Bridge.cs) 100% verbatim):

1. **`[WIRE 1]` Imports & NinjaScript Properties:** Import `WireSdk` and `WireSdk.NinjaTrader8`, and expose `WireApiKey`, `WireBaseUrl`, `FailClosed`, and `FlattenOnShock`.
2. **`[WIRE 2]` Lifecycle (`State.SetDefaults` / `State.DataLoaded` / `State.Terminated`):** Acquire the shared bridge once in `State.DataLoaded`, subscribe to events, and always call `WireNT8Bridge.Release()` in `State.Terminated`.
3. **`[WIRE 3]` Entry Gate in `OnBarUpdate()`:** Place `if (State == State.Realtime && !WireNT8Bridge.IsTradingSafe)` **after** your existing position/exit logic and **immediately before** `EnterLong()` / `EnterShort()`.
   - When `FlattenOnShock == false`, open positions continue managing their stops, targets, and trend exits normally while **new entries are blocked** during `RED_LOCKOUT`.
   - When `FlattenOnShock == true`, any open position is defensively flattened with `ExitLong("WIRE_Shock_Exit")` / `ExitShort("WIRE_Shock_Exit")` before returning.
4. **`[WIRE 4]` Soft-Bypass Awareness & Optional `GetLockoutsAsync(10)` Audit:** Log when `WireNT8Bridge.ShieldPaused` / `WireNT8Bridge.PausedUntil` is active (entries remain enabled), optionally read `WireNT8Bridge.DirectionalBias`, and optionally fetch the last 10 lockouts asynchronously on startup without blocking `OnBarUpdate()`.

```csharp
using System;
using System.ComponentModel;
using System.ComponentModel.DataAnnotations;
using System.Threading.Tasks;
using NinjaTrader.Cbi;
using NinjaTrader.NinjaScript;
using NinjaTrader.NinjaScript.Indicators;
using NinjaTrader.NinjaScript.Strategies;
// [WIRE 1] Add WIRE SDK namespaces
using WireSdk;
using WireSdk.NinjaTrader8;

namespace NinjaTrader.NinjaScript.Strategies
{
    public class EmaCrossoverBreakout : Strategy
    {
        private const string PlaceholderKey = "wire_live_YOUR_API_KEY";

        private EMA _fastEma;
        private EMA _slowEma;
        private bool _bridgeAcquired;
        private bool _lastPausedLogged;

        // [WIRE 1] Add WIRE NinjaScript Properties
        [NinjaScriptProperty]
        [Display(Name = "WIRE API Key (or WIRE_API_KEY env)", Order = 1, GroupName = "WIRE — Macro Sentiment Shield")]
        public string WireApiKey { get; set; }

        [NinjaScriptProperty]
        [Display(Name = "WIRE Base URL", Order = 2, GroupName = "WIRE — Macro Sentiment Shield")]
        public string WireBaseUrl { get; set; }

        [NinjaScriptProperty]
        [Display(Name = "Fail Closed on Disconnect", Order = 3, GroupName = "WIRE — Macro Sentiment Shield")]
        public bool FailClosed { get; set; }

        [NinjaScriptProperty]
        [Display(Name = "Flatten Open Position on Macro Shock", Order = 4, GroupName = "WIRE — Macro Sentiment Shield")]
        public bool FlattenOnShock { get; set; }

        protected override void OnStateChange()
        {
            if (State == State.SetDefaults)
            {
                Description = "9/21 EMA crossover strategy gated by WIRE — Macro Sentiment Shield & Circuit-Breaker API.";
                Name = "EmaCrossoverBreakout";
                Calculate = Calculate.OnBarClose;
                EntriesPerDirection = 1;
                EntryHandling = EntryHandling.AllEntries;
                IsOverlay = true;

                // [WIRE 2] Default WIRE configuration
                WireApiKey = PlaceholderKey;
                WireBaseUrl = WireClientOptions.DefaultBaseUrl;
                FailClosed = false;
                FlattenOnShock = false; // Set true to auto-flatten open trades on shock
            }
            else if (State == State.Configure)
            {
                SetStopLoss(CalculationMode.Ticks, 24);
                SetProfitTarget(CalculationMode.Ticks, 48);
            }
            else if (State == State.DataLoaded)
            {
                _fastEma = EMA(9);
                _slowEma = EMA(21);

                // [WIRE 2] Acquire shared ref-counted WebSocket bridge
                string key = ResolveApiKey();
                if (!string.IsNullOrWhiteSpace(key))
                {
                    WireNT8Bridge.OnShockAlert += OnWireShockAlert;
                    WireNT8Bridge.OnStateChanged += OnWireStateChanged;
                    WireNT8Bridge.OnCooldownCleared += OnWireCooldownCleared;
                    WireNT8Bridge.OnAuthError += OnWireAuthError;

                    WireNT8Bridge.Acquire(
                        apiKey: key,
                        baseUrl: WireBaseUrl,
                        failMode: FailClosed ? WireFailMode.Closed : WireFailMode.Open
                    );
                    _bridgeAcquired = true;
                    Print("[WIRE NT8] Bridge acquired (shared WebSocket session).");

                    // [WIRE 4] Optional non-blocking startup audit of recent RED_LOCKOUT events
                    LogRecentLockoutsInBackground();
                }
                else
                {
                    Print("[WIRE NT8 WARN] No WIRE API key configured; set WireApiKey property or WIRE_API_KEY env var.");
                }
            }
            else if (State == State.Terminated)
            {
                // [WIRE 2] Always unsubscribe & release shared bridge reference
                if (_bridgeAcquired)
                {
                    WireNT8Bridge.OnShockAlert -= OnWireShockAlert;
                    WireNT8Bridge.OnStateChanged -= OnWireStateChanged;
                    WireNT8Bridge.OnCooldownCleared -= OnWireCooldownCleared;
                    WireNT8Bridge.OnAuthError -= OnWireAuthError;
                    WireNT8Bridge.Release();
                    _bridgeAcquired = false;
                    Print("[WIRE NT8] Bridge released.");
                }
            }
        }

        protected override void OnBarUpdate()
        {
            if (CurrentBar < 25) return;

            // 1. Existing position exits ALWAYS run cleanly (even during a lockout)
            if (Position.MarketPosition == MarketPosition.Long && CrossBelow(_fastEma, _slowEma, 1))
            {
                ExitLong("TrendExitLong");
                return;
            }
            if (Position.MarketPosition == MarketPosition.Short && CrossAbove(_fastEma, _slowEma, 1))
            {
                ExitShort("TrendExitShort");
                return;
            }

            // ------------------------------------------------------------------
            // [WIRE 3] O(1) Order-Entry Gate (Zero Network / Disk I/O)
            // Placed directly BEFORE EnterLong() / EnterShort().
            // Scoped to State.Realtime so historical Strategy Analyzer backtests still run.
            // ------------------------------------------------------------------
            if (State == State.Realtime)
            {
                if (!WireNT8Bridge.IsTradingSafe)
                {
                    // Optional defensive flatten if a macro shock arrives while positioned
                    if (FlattenOnShock && Position.MarketPosition != MarketPosition.Flat)
                    {
                        if (Position.MarketPosition == MarketPosition.Long) ExitLong("WIRE_Shock_Exit");
                        if (Position.MarketPosition == MarketPosition.Short) ExitShort("WIRE_Shock_Exit");
                    }
                    return; // Block all new entries during RED_LOCKOUT (or FailClosed disconnect)
                }

                // [WIRE 4] Soft-bypass awareness (IsTradingSafe stays true while ShieldPaused is true)
                if (WireNT8Bridge.ShieldPaused)
                {
                    if (!_lastPausedLogged)
                    {
                        _lastPausedLogged = true;
                        Print(string.Format(
                            "[WIRE PAUSED] Soft bypass active (until {0}). Entries remain enabled.",
                            string.IsNullOrEmpty(WireNT8Bridge.PausedUntil) ? "manual resume" : WireNT8Bridge.PausedUntil
                        ));
                    }
                }
                else if (_lastPausedLogged)
                {
                    _lastPausedLogged = false;
                    Print("[WIRE GREEN] Shield protection active again.");
                }
            }

            // Optional WIRE directional sentiment bias filter [-1.0, +1.0] (neutral 0.0 in historical backtests)
            double bias = State == State.Realtime ? WireNT8Bridge.DirectionalBias : 0.0;

            // 2. Evaluate new entries (only reached when WireNT8Bridge.IsTradingSafe == true)
            if (Position.MarketPosition == MarketPosition.Flat)
            {
                if (CrossAbove(_fastEma, _slowEma, 1) && Close[0] > Open[0] && bias >= -0.25)
                {
                    EnterLong(1, "EmaLong");
                }
                else if (CrossBelow(_fastEma, _slowEma, 1) && Close[0] < Open[0] && bias <= 0.25)
                {
                    EnterShort(1, "EmaShort");
                }
            }
        }

        private void LogRecentLockoutsInBackground()
        {
            // Never await or .Result on the NT8 bar thread — run asynchronously
            Task.Run(async () =>
            {
                try
                {
                    WireLogEntry[] recent = await WireNT8Bridge.GetLockoutsAsync(10).ConfigureAwait(false);
                    Print(string.Format("[WIRE AUDIT] Loaded {0} recent RED_LOCKOUT event(s).", recent.Length));
                }
                catch (Exception ex)
                {
                    Print("[WIRE AUDIT WARN] " + ex.Message);
                }
            });
        }

        private void OnWireShockAlert(object sender, WireMacroEvent ev)
        {
            Print(string.Format(
                "[WIRE {0}] {1}s cooldown | Bias={2:F2} | Paused={3} | {4}",
                ev.ShieldPaused ? "SHOCK_BYPASSED" : "RED_LOCKOUT",
                ev.CooldownSeconds,
                ev.DirectionalBias,
                ev.ShieldPaused,
                ev.Headline
            ));
        }

        private void OnWireStateChanged(object sender, WireStateSnapshot snap)
        {
            Print(string.Format(
                "[WIRE STATE] Status={0} | Safe={1} | Paused={2} | Cooldown={3}s",
                WireNT8Bridge.CurrentStatus,
                snap.TradingAllowed,
                snap.ShieldPaused,
                snap.CooldownRemainingSeconds
            ));
        }

        private void OnWireCooldownCleared(object sender, WireCooldownClearedEvent ev)
        {
            Print(string.Format("[WIRE GREEN_CLEAR] Cooldown cleared ({0}). Trading resumed.", ev.Reason));
        }

        private void OnWireAuthError(object sender, WireAuthErrorEventArgs args)
        {
            Print(string.Format("[WIRE AUTH/CAP ERROR] code={0} | {1}", args.Code, args.Message));
        }

        private string ResolveApiKey()
        {
            if (!string.IsNullOrWhiteSpace(WireApiKey)
                && !string.Equals(WireApiKey.Trim(), PlaceholderKey, StringComparison.Ordinal))
            {
                return WireApiKey.Trim();
            }
            string envKey = Environment.GetEnvironmentVariable("WIRE_API_KEY");
            if (!string.IsNullOrWhiteSpace(envKey)
                && !string.Equals(envKey.Trim(), PlaceholderKey, StringComparison.Ordinal))
            {
                return envKey.Trim();
            }
            return string.Empty;
        }
    }
}
```

> **Note on `GetLockoutsAsync(10)` & Pause Awareness:**
> - `WireNT8Bridge.GetLockoutsAsync(int limit = 10, CancellationToken ct = default(CancellationToken))` delegates to `WireClient.GetLockoutsAsync(limit, ct)`, which queries `GET /v1/logs?status=RED_LOCKOUT&limit=10` (backed by persistent SQLite `lockout_history` on `v3.2.0+`, populating `Id`, `TriggerFamily`, and `SourceDomain` on `WireLogEntry`) and applies graceful client-side filtering (`Status == "RED_LOCKOUT"` or `ShockAlert == true`) for `v3.1.0` compatibility. Always invoke it off the `OnBarUpdate()` thread (e.g., via `Task.Run`).
> - During a soft bypass (`WireNT8Bridge.ShieldPaused == true`), `WireNT8Bridge.IsTradingSafe` remains **`true`** so your strategy is not halted unexpectedly while `WireStatusHUD` shows `PAUSED (BYPASS ACTIVE)`.

![NinjaTrader 8 Strategies setup dialog for WireSampleStrategy configured on Sim101 with Flatten Open Position on Macro Shock checked and placeholder wire_live_YOUR_API_KEY](../assets/nt8_6_strategies_wire_sample.png)

*Figure 6 — NinjaTrader 8 **Strategies** setup dialog for `WireSampleStrategy` on `Sim101` (`Flatten Open Position on Macro...` checked, `WIRE API Key` set to placeholder `wire_live_YOUR_API_KEY`, `WIRE Base URL` set to `https://wire.sovereigngrid.app`, and `Account` set to `Sim101`).*

![NinjaTrader 8 Control Center Strategies tab showing WireSampleStrategy enabled on MES MAR27 5 Minute with Account Sim101 on Simulation connection](../assets/nt8_7_control_center_strategies_sim101.png)

*Figure 7 — Active NinjaTrader 8 Control Center **Strategies** row showing `WireSampleStrategy` enabled on `MES MAR27` (`5 Minute`), `Account: Sim101`, and `Connection: Simulation`.*

**Expected `NinjaScript Output` log lines (Control Center → New → NinjaScript Output):**

```text
[WIRE NT8] Bridge acquired (shared WebSocket session).
[WIRE STATE] Status=GREEN_CLEAR | Safe=True | Paused=False | Cooldown=0s
[WIRE RED_LOCKOUT] 300s cooldown | Bias=-0.82 | Paused=False | U.S. November Core CPI rises 0.4% MoM vs 0.3% expected
[WIRE STATE] Status=RED_LOCKOUT | Safe=False | Paused=False | Cooldown=285s
[WIRE PAUSED] Soft bypass active (until 2026-12-15T16:00:00Z). Entries remain enabled.
[WIRE GREEN_CLEAR] Cooldown cleared (admin_override). Trading resumed.
```

*(If `WireSampleStrategy` is enabled before replacing `wire_live_YOUR_API_KEY` or setting the `WIRE_API_KEY` Windows environment variable, NinjaScript Output logs `[WIRE NT8 WARN] No WIRE API key configured; set WireApiKey property or WIRE_API_KEY env var.`)*

---

## Part 4 — Broad C# / .NET Platforms (`sdk/csharp/WireClient.cs`)

Outside NinjaTrader 8, integrate [`WireClient.cs`](../sdk/csharp/WireClient.cs) directly (or add a project reference to [`WireClient.csproj`](../sdk/csharp/WireClient.csproj), which compiles `WireClient.cs` into `WireSdk.dll` targeting `netstandard2.0` with zero NuGet packages):

```bash
dotnet build sdk/csharp/WireClient.csproj -c Release
```

### Core `WireClient` Lifecycle, Pause Awareness & `GetLockoutsAsync(10)`

> **Exact Method Names:** `WireClient.Start()` and `WireClient.Stop()` are synchronous lifecycle methods that start/stop the internal background WebSocket (or SSE) loop cleanly. REST endpoints (`GetStatusAsync`, `GetLogsAsync`, `GetLockoutsAsync`) are `async Task<...>` methods.

```csharp
using System;
using System.Threading.Tasks;
using WireSdk;

public static class WireExample
{
    public static async Task Main()
    {
        var options = new WireClientOptions
        {
            ApiKey = Environment.GetEnvironmentVariable("WIRE_API_KEY") ?? "wire_live_YOUR_API_KEY",
            BaseUrl = WireClientOptions.DefaultBaseUrl,     // "https://wire.sovereigngrid.app"
            FailMode = WireFailMode.Closed,                 // WireFailMode.Open (default) or WireFailMode.Closed
            Transport = WireTransport.WebSocket,            // or WireTransport.ServerSentEvents (/v1/stream)
            AuthHeaderMode = WireAuthHeaderMode.Bearer,     // or WireAuthHeaderMode.XApiKey
            StopOnConnectionLimit = true                    // Halts reconnect loop on 4009 cap
        };

        using (var client = new WireClient(options))
        {
            client.OnConnected += (s, info) =>
                Console.WriteLine($"[WIRE] Connected via {info.Transport} ({info.ActiveConnections}/{info.MaxConnections} slots, plan={info.Plan})");
            client.OnShockAlert += (s, ev) =>
                Console.WriteLine($"[WIRE SHOCK] {ev.CooldownSeconds}s | Paused={ev.ShieldPaused} | {ev.Headline}");
            client.OnStateChanged += (s, snap) =>
                Console.WriteLine($"[WIRE STATE] Status={client.CurrentStatus} | Safe={client.IsTradingSafe} | Paused={snap.ShieldPaused}");
            client.OnCooldownCleared += (s, cl) =>
                Console.WriteLine($"[WIRE CLEAR] Cooldown cleared ({cl.Reason}).");
            client.OnAuthError += (s, err) =>
                Console.WriteLine($"[WIRE AUTH/CAP {err.Code}] {err.Message}");

            // Start background WebSocket listener and wait up to 5s for initial state_snapshot
            client.Start();
            client.WaitUntilReady(5000);

            // O(1) order-entry gate check (zero network I/O)
            if (client.IsTradingSafe)
            {
                if (client.ShieldPaused)
                {
                    Console.WriteLine($"WIRE PAUSED (until {client.PausedUntil}) — soft bypass active, trading allowed.");
                }
                else
                {
                    Console.WriteLine($"WIRE GREEN — safe to trade (bias={client.DirectionalBias:+0.00;-0.00;0.00}).");
                }
            }
            else
            {
                Console.WriteLine($"WIRE BLOCKED ({client.CurrentStatus}) — {client.CooldownRemainingSeconds}s remaining.");
            }

            // Recent RED_LOCKOUT history:
            // Sends GET /v1/logs?status=RED_LOCKOUT&limit=10
            // - WIRE v3.2.0+: queries persistent SQLite lockout_history directly (survives restarts; includes Id, TriggerFamily, SourceDomain).
            // - WIRE v3.1.0 : server ignores ?status=; GetLockoutsAsync gracefully filters client-side
            //                 (Status == "RED_LOCKOUT" || ShockAlert) and slices to limit.
            WireLogEntry[] recentLockouts = await client.GetLockoutsAsync(10);
            Console.WriteLine($"Recent lockouts returned: {recentLockouts.Length}");

            client.Stop();
        }
    }
}
```

### Platform-Specific Integration Recipes

#### 1. cTrader (cAlgo / cBot — `.NET 6+` / `.NET Standard 2.0`)
Reference [`WireClient.csproj`](../sdk/csharp/WireClient.csproj) (or copy [`WireClient.cs`](../sdk/csharp/WireClient.cs) into your cBot) and set `AccessRights.Internet`:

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
        _wire = new WireClient(WireApiKey, WireClientOptions.DefaultBaseUrl, WireFailMode.Open);
        _wire.OnShockAlert += (s, ev) => Print($"[WIRE] Shock {ev.CooldownSeconds}s | Paused={ev.ShieldPaused}: {ev.Headline}");
        _wire.OnAuthError += (s, err) => Print($"[WIRE AUTH/CAP {err.Code}] {err.Message}");
        _wire.Start();
    }

    protected override void OnBar()
    {
        if (!_wire.IsTradingSafe) return;
        // Place your cBot ExecuteMarketOrder(...) logic here
    }

    protected override void OnStop()
    {
        _wire?.Dispose();
    }
}
```

#### 2. Quantower (`.NET 6 / .NET 8`)
Add [`WireClient.csproj`](../sdk/csharp/WireClient.csproj) as a project reference in your Quantower Strategy solution:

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
        _wire = new WireClient(WireApiKey, WireClientOptions.DefaultBaseUrl, WireFailMode.Closed);
        _wire.Start();
    }

    private void OnSignal()
    {
        if (!_wire.IsTradingSafe) return;
        // Submit Quantower PlaceOrder(...) call here
    }

    protected override void OnStop()
    {
        _wire?.Dispose();
    }
}
```

#### 3. MultiCharts .NET (`.NET Framework 4.8+`)
Include [`WireClient.cs`](../sdk/csharp/WireClient.cs) directly in your MultiCharts .NET PowerLanguage assembly references (zero NuGet dependencies; TLS 1.2 is enabled automatically by `WireClient`'s static constructor):

```csharp
using PowerLanguage.Strategy;
using WireSdk;

public class WireMultiChartsSignal : SignalObject
{
    public string WireApiKey { get; set; } = "wire_live_YOUR_API_KEY";
    private WireClient _wire;

    protected override void StartCalc()
    {
        _wire = new WireClient(WireApiKey, WireClientOptions.DefaultBaseUrl, WireFailMode.Open);
        _wire.Start();
    }

    protected override void CalcBar()
    {
        if (!_wire.IsTradingSafe) return;
        // Generate MultiCharts .NET entry order here
    }

    protected override void Destroy()
    {
        _wire?.Dispose();
    }
}
```

#### 4. QuantConnect (LEAN C# — `.NET 6 / .NET 8`)
Include [`WireClient.cs`](../sdk/csharp/WireClient.cs) (or reference [`WireClient.csproj`](../sdk/csharp/WireClient.csproj)) and guard live startup with `if (LiveMode)` so historical backtests never open a live WebSocket:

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
        _wire = new WireClient(key, WireClientOptions.DefaultBaseUrl, WireFailMode.Open);
        if (LiveMode)
        {
            _wire.Start();
            _wire.WaitUntilReady(5000);
        }
    }

    public override void OnData(Slice data)
    {
        if (LiveMode && !_wire.IsTradingSafe) return;
        // Submit live LEAN orders here
    }

    public override void OnEndOfAlgorithm()
    {
        _wire?.Dispose();
    }
}
```

#### 5. Interactive Brokers (IBKR C# TWS API — `.NET 6–8`)
Maintain **one** shared `WireClient` instance inside your TWS/IB Gateway order router and check `CanSubmitOrder()` right before `EClientSocket.placeOrder(...)`:

```csharp
using System;
using WireSdk;

public sealed class IbkrWireOrderGate : IDisposable
{
    private readonly WireClient _wire;

    public IbkrWireOrderGate(string apiKey = "wire_live_YOUR_API_KEY")
    {
        _wire = new WireClient(apiKey, WireClientOptions.DefaultBaseUrl, WireFailMode.Closed);
        _wire.OnAuthError += (s, err) => Console.WriteLine($"[WIRE AUTH {err.Code}] {err.Message}");
        _wire.Start();
        _wire.WaitUntilReady(5000);
    }

    public bool CanSubmitOrder()
    {
        return _wire.IsTradingSafe;
    }

    public bool IsSoftBypassActive => _wire.ShieldPaused;

    public void Dispose()
    {
        _wire.Dispose();
    }
}
```

---

## Part 5 — Troubleshooting & Anti-Sharing Caps

### Error Codes & Exact SDK Behavior

| Code | Transport / Source | Meaning | SDK / HUD Behavior | How to Fix |
| :--- | :--- | :--- | :--- | :--- |
| **`4003`** | WS close `4003`, `auth_revoked` / `auth_error` frame, or HTTP `403` | API key was **revoked** or prepaid pass **expired**. | `WireClient` fires `OnAuthError`, sets `HasAuthError = true`, and **halts reconnect loop immediately**. `WireStatusHUD` turns red with `STATUS: AUTH ERROR (4003)`. | Check your subscription / key status in the WIRE portal, rotate or renew your key, update `WIRE_API_KEY` (or `WireApiKey`), and restart NT8 / your bot. |
| **`4001`** or **`1008`** | WS close `4001` (or RFC 6455 `1008` on `v3.1.0`), `auth_error` frame, or HTTP `401` | Missing, malformed, or invalid API key (or accidental `?api_key=` query param — REST/SSE require headers). | `WireClient` fires `OnAuthError` and halts reconnect loop. `WireStatusHUD` displays `STATUS: AUTH ERROR (4001)` or `(1008)`. | Verify your key starts with `wire_live_` with no trailing spaces/newlines. If you set `WIRE_API_KEY` via `setx`, **restart NinjaTrader 8** so it reads the new env var. |
| **`4009`** | WS close `4009` / `connection_limit_exceeded` frame, or SSE HTTP `429` with header `X-WIRE-Error-Code: 4009` | **Shared WS + SSE concurrency cap exceeded** (**Standard:** `1`, **Pro:** `3`, **Firm:** `5`). | Fires `OnConnectionLimitExceeded` and `OnAuthError`. With default `StopOnConnectionLimit = true`, reconnect halts cleanly and `WireStatusHUD` displays `STATUS: AUTH ERROR (4009)`. | Close duplicate bots/terminals sharing the same key, or upgrade to **Pro** (`3` streams) / **Firm** (`5` streams). In NinjaTrader 8, **never** instantiate `new WireClient(...)` per strategy — always use `WireNT8Bridge.Acquire(...)` so all charts share 1 session. |
| **`429`** | HTTP `429` *(without `X-WIRE-Error-Code: 4009`)* with `Retry-After`, `X-RateLimit-Limit`, `X-RateLimit-Remaining` | **REST rate limit exceeded** (**Standard:** `60 req/min`, **Pro:** `180 req/min`, **Firm:** `300 req/min`, 60s sliding window). | REST methods throw `WireApiException` (`Code == 429`, `RetryAfterSeconds` populated). SSE reconnect honors `Retry-After` seconds automatically. | Never call `GetStatusAsync()` or `GetLockoutsAsync()` inside `OnBarUpdate()` or `OnTick()`. Read the O(1) cached `IsTradingSafe` property fed by the WebSocket stream instead. |

### Why `WireNT8Bridge` Prevents Accidental Multi-Chart `4009` Errors

Without a shared bridge, attaching a WIRE indicator to 2+ charts in NinjaTrader 8 would immediately open multiple WebSockets and breach the **Standard** tier cap (`1` concurrent stream), triggering `4009`.

With [`WireNT8Bridge.cs`](../sdk/csharp/WireNT8Bridge.cs):
- **10 charts with `WireStatusHUD` + 5 automated strategies** inside one NinjaTrader 8 instance → `WireNT8Bridge.RefCount == 15`, **active WIRE WebSocket connections == `1`**.
- Always pair every `WireNT8Bridge.Acquire(...)` in `State.DataLoaded` with `WireNT8Bridge.Release()` in `State.Terminated` (guarded by a `_bridgeAcquired` flag) so disabling or closing a chart properly decrements `RefCount`.
- If you still see `4009`, check for a second NinjaTrader 8 process, a VPS running a Python/Node/cTrader bot on the same key, or an older custom strategy creating `new WireClient(...)` directly.

### TLS 1.2 on `.NET Framework 4.8` (NinjaTrader 8 & MultiCharts .NET)

`https://wire.sovereigngrid.app` and `wss://wire.sovereigngrid.app/v1/ws` require **TLS 1.2+**.

- [`WireClient.cs`](../sdk/csharp/WireClient.cs) automatically executes `ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;` inside its `static WireClient()` constructor (a safe no-op on `.NET 6–8+` where OS TLS 1.2/1.3 policy applies automatically).
- If an older Windows 10 / Windows Server VPS still reports `AuthenticationException` or `Could not create SSL/TLS secure channel`:
  1. Confirm **.NET Framework 4.8** (or newer) is installed and Windows Update root certificates are up to date.
  2. Verify Windows Schannel / `.NET` strong crypto is not disabled by legacy Group Policy (`SchUseStrongCrypto = 1`).
  3. Confirm local firewalls or antivirus HTTPS inspection allow outbound TCP port `443` WebSocket (`wss://`) upgrades to `wire.sovereigngrid.app`.

---

## Related Guides & References

- **Sibling Quickstart Guides:**
  - [Python Quickstart Guide](PYTHON_QUICKSTART.md) — Python async/sync SDK, trading bot examples, and broker adapters.
  - [Cloud & No-Code Webhook Gate Guide](CLOUD_NOCODE_GUIDE.md) — Cloudflare Workers, AWS Lambda, TradingView webhooks, n8n, and Make.com blueprints.
- **SDK & API Specifications:**
  - [C# / .NET & NinjaTrader 8 SDK README](../sdk/csharp/README.md)
  - [WIRE OpenAPI 3.1.0 Specification (`openapi_v1.yaml`)](../sdk/cloud/openapi_v1.yaml)
  - Core Source Files: [`WireClient.cs`](../sdk/csharp/WireClient.cs) · [`WireClient.csproj`](../sdk/csharp/WireClient.csproj) · [`WireNT8Bridge.cs`](../sdk/csharp/WireNT8Bridge.cs) · [`WireStatusHUD.cs`](../sdk/csharp/WireStatusHUD.cs) · [`WireSampleStrategy.cs`](../sdk/csharp/WireSampleStrategy.cs) · [`build_nt8_zip.py`](../sdk/csharp/build_nt8_zip.py)
