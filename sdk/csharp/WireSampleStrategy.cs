// ==============================================================================
// WIRE — Macro Sentiment Shield & Circuit-Breaker API
// NinjaTrader 8 Sample Strategy (Drop-In Circuit-Breaker Gate Example)
// ==============================================================================
// INSTALLATION:
//   Option A (Recommended): Import WIRE_NinjaTrader8_AddOn.zip via
//     Control Center -> Tools -> Import -> NinjaScript Add-On...
//   Option B (Manual):
//     1. Place WireClient.cs and WireNT8Bridge.cs in:
//          Documents\NinjaTrader 8\bin\Custom\AddOns\
//     2. Place WireStatusHUD.cs in:
//          Documents\NinjaTrader 8\bin\Custom\Indicators\
//     3. Place this file in:
//          Documents\NinjaTrader 8\bin\Custom\Strategies\
//   Configure WireApiKey via NT8 Strategy Properties (or Windows User
//   environment variable WIRE_API_KEY) — NEVER hardcode real keys in source.
// ==============================================================================

using System;
using System.ComponentModel;
using System.ComponentModel.DataAnnotations;
using NinjaTrader.Cbi;
using NinjaTrader.NinjaScript;
using NinjaTrader.NinjaScript.Strategies;
using WireSdk;
using WireSdk.NinjaTrader8;

namespace NinjaTrader.NinjaScript.Strategies
{
    public class WireSampleStrategy : Strategy
    {
        private const string PlaceholderKey = "wire_live_YOUR_API_KEY";

        private bool _bridgeAcquired;
        private bool _lastPausedLogged;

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
                Description = "Sample NinjaTrader 8 strategy gated by WIRE — Macro Sentiment Shield & Circuit-Breaker API.";
                Name = "WireSampleStrategy";
                Calculate = Calculate.OnBarClose;
                IsOverlay = true;
                WireApiKey = PlaceholderKey;
                WireBaseUrl = WireClientOptions.DefaultBaseUrl;
                FailClosed = false;
                FlattenOnShock = true;
            }
            else if (State == State.DataLoaded)
            {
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
                }
                else
                {
                    Print("[WIRE NT8 WARN] No WIRE API key configured; set WireApiKey property or WIRE_API_KEY env var.");
                }
            }
            else if (State == State.Terminated)
            {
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
            if (CurrentBar < 20) return;
            if (State != State.Realtime) return;

            // ------------------------------------------------------------------
            // O(1) WIRE — Macro Sentiment Shield Order-Entry Gate (Zero I/O)
            // ------------------------------------------------------------------
            if (!WireNT8Bridge.IsTradingSafe)
            {
                // Optional defensive flatten if a macro shock arrived while positioned
                if (FlattenOnShock && Position.MarketPosition != MarketPosition.Flat)
                {
                    if (Position.MarketPosition == MarketPosition.Long) ExitLong("WIRE_Shock_Exit");
                    if (Position.MarketPosition == MarketPosition.Short) ExitShort("WIRE_Shock_Exit");
                }
                return;
            }

            // Soft bypass awareness: during a scheduled shield pause, IsTradingSafe remains true.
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

            // Optional WIRE directional sentiment bias filter [-1.0, +1.0]
            double bias = WireNT8Bridge.DirectionalBias;

            // Replace with your own entry signal logic:
            if (Position.MarketPosition == MarketPosition.Flat && Close[0] > Open[0] && bias >= -0.25)
            {
                // EnterLong(1, "SampleLong");
            }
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
