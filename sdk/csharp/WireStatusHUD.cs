// ==============================================================================
// WIRE — Macro Sentiment Shield & Circuit-Breaker API
// NinjaTrader 8 Live Chart Status HUD Indicator (WireStatusHUD)
// ==============================================================================
// Displays a live corner badge branded "WIRE — Macro Sentiment Shield" showing:
//   - GREEN      : Connected & clear to trade (with directional bias)
//   - LOCKOUT    : Active RED_LOCKOUT with live countdown, trigger & headline
//   - PAUSED     : Soft bypass active (IsTradingSafe == true, shows PausedUntil)
//   - OFFLINE    : Disconnected / awaiting API key
//   - AUTH ERROR : Fatal auth rejection (4001/4003) or connection cap (4009)
//
// Shares a single WebSocket connection with all other NT8 charts and strategies
// through WireNT8Bridge (protects Standard 2 / Pro 5 session limits).
// ==============================================================================

using System;
using System.ComponentModel;
using System.ComponentModel.DataAnnotations;
using System.Globalization;
using System.Text;
using System.Windows.Media;
using NinjaTrader.Gui.Tools;
using NinjaTrader.NinjaScript;
using NinjaTrader.NinjaScript.DrawingTools;
using WireSdk;
using WireSdk.NinjaTrader8;

namespace NinjaTrader.NinjaScript.Indicators
{
    public class WireStatusHUD : Indicator
    {
        private const string PlaceholderKey = "wire_live_YOUR_API_KEY";
        private const string HudTag = "WIRE_STATUS_HUD_BADGE";

        private bool _bridgeAcquired;
        private bool _eventsSubscribed;
        private System.Timers.Timer _refreshTimer;
        private SimpleFont _hudFont;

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
        [Display(Name = "HUD Corner Position", Order = 4, GroupName = "WIRE — Macro Sentiment Shield")]
        public TextPosition HudPosition { get; set; }

        [NinjaScriptProperty]
        [Range(8, 24)]
        [Display(Name = "Font Size", Order = 5, GroupName = "WIRE — Macro Sentiment Shield")]
        public int FontSize { get; set; }

        [NinjaScriptProperty]
        [Range(10, 100)]
        [Display(Name = "Background Opacity (%)", Order = 6, GroupName = "WIRE — Macro Sentiment Shield")]
        public int BackgroundOpacity { get; set; }

        [NinjaScriptProperty]
        [Display(Name = "Show Last Headline", Order = 7, GroupName = "WIRE — Macro Sentiment Shield")]
        public bool ShowHeadline { get; set; }

        protected override void OnStateChange()
        {
            if (State == State.SetDefaults)
            {
                Description = "Live status HUD badge for WIRE — Macro Sentiment Shield & Circuit-Breaker API.";
                Name = "WireStatusHUD";
                Calculate = Calculate.OnEachTick;
                IsOverlay = true;
                DisplayInDataBox = false;
                DrawOnPricePanel = true;
                PaintPriceMarkers = false;
                IsSuspendedWhileInactive = false;

                WireApiKey = PlaceholderKey;
                WireBaseUrl = WireClientOptions.DefaultBaseUrl;
                FailClosed = false;
                HudPosition = TextPosition.TopRight;
                FontSize = 11;
                BackgroundOpacity = 85;
                ShowHeadline = true;
            }
            else if (State == State.DataLoaded)
            {
                _hudFont = new SimpleFont("Consolas", Math.Max(8, FontSize)) { Bold = true };

                SubscribeBridgeEvents();

                string key = ResolveApiKey();
                if (!string.IsNullOrWhiteSpace(key))
                {
                    WireNT8Bridge.Acquire(
                        apiKey: key,
                        baseUrl: WireBaseUrl,
                        failMode: FailClosed ? WireFailMode.Closed : WireFailMode.Open
                    );
                    _bridgeAcquired = true;
                }

                StartRefreshTimer();
            }
            else if (State == State.Realtime)
            {
                RenderHud();
            }
            else if (State == State.Terminated)
            {
                StopRefreshTimer();
                UnsubscribeBridgeEvents();

                if (_bridgeAcquired)
                {
                    WireNT8Bridge.Release();
                    _bridgeAcquired = false;
                }
            }
        }

        protected override void OnBarUpdate()
        {
            if (State == State.Realtime)
            {
                RenderHud();
            }
        }

        private void SubscribeBridgeEvents()
        {
            if (_eventsSubscribed) return;
            WireNT8Bridge.OnConnected += HandleBridgeConnected;
            WireNT8Bridge.OnDisconnected += HandleBridgeDisconnected;
            WireNT8Bridge.OnStateChanged += HandleBridgeStateChanged;
            WireNT8Bridge.OnShockAlert += HandleBridgeShockAlert;
            WireNT8Bridge.OnCooldownCleared += HandleBridgeCooldownCleared;
            WireNT8Bridge.OnAuthError += HandleBridgeAuthError;
            _eventsSubscribed = true;
        }

        private void UnsubscribeBridgeEvents()
        {
            if (!_eventsSubscribed) return;
            WireNT8Bridge.OnConnected -= HandleBridgeConnected;
            WireNT8Bridge.OnDisconnected -= HandleBridgeDisconnected;
            WireNT8Bridge.OnStateChanged -= HandleBridgeStateChanged;
            WireNT8Bridge.OnShockAlert -= HandleBridgeShockAlert;
            WireNT8Bridge.OnCooldownCleared -= HandleBridgeCooldownCleared;
            WireNT8Bridge.OnAuthError -= HandleBridgeAuthError;
            _eventsSubscribed = false;
        }

        private void StartRefreshTimer()
        {
            StopRefreshTimer();
            _refreshTimer = new System.Timers.Timer(1000.0);
            _refreshTimer.AutoReset = true;
            _refreshTimer.Elapsed += HandleTimerElapsed;
            _refreshTimer.Start();
        }

        private void StopRefreshTimer()
        {
            if (_refreshTimer != null)
            {
                try
                {
                    _refreshTimer.Stop();
                    _refreshTimer.Elapsed -= HandleTimerElapsed;
                    _refreshTimer.Dispose();
                }
                catch { }
                _refreshTimer = null;
            }
        }

        private void HandleTimerElapsed(object sender, System.Timers.ElapsedEventArgs e)
        {
            RequestHudRedraw();
        }

        private void HandleBridgeConnected(object sender, WireConnectionInfo info)
        {
            RequestHudRedraw();
        }

        private void HandleBridgeDisconnected(object sender, string reason)
        {
            RequestHudRedraw();
        }

        private void HandleBridgeStateChanged(object sender, WireStateSnapshot snapshot)
        {
            RequestHudRedraw();
        }

        private void HandleBridgeShockAlert(object sender, WireMacroEvent ev)
        {
            RequestHudRedraw();
        }

        private void HandleBridgeCooldownCleared(object sender, WireCooldownClearedEvent ev)
        {
            RequestHudRedraw();
        }

        private void HandleBridgeAuthError(object sender, WireAuthErrorEventArgs args)
        {
            RequestHudRedraw();
        }

        private void RequestHudRedraw()
        {
            if (State != State.Realtime) return;
            try
            {
                TriggerCustomEvent(OnHudRefreshTriggered, null);
            }
            catch
            {
                // Ignored if chart is shutting down
            }
        }

        private void OnHudRefreshTriggered(object state)
        {
            if (State != State.Realtime) return;
            RenderHud();
            try { ForceRefresh(); } catch { }
        }

        private void RenderHud()
        {
            if (ChartControl == null) return;

            bool hasAuthError = WireNT8Bridge.HasAuthError;
            bool isConnected = WireNT8Bridge.IsConnected;
            bool isSafe = WireNT8Bridge.IsTradingSafe;
            bool isPaused = WireNT8Bridge.ShieldPaused;
            string pausedUntil = WireNT8Bridge.PausedUntil;
            int cooldownSec = WireNT8Bridge.CooldownRemainingSeconds;
            double bias = WireNT8Bridge.DirectionalBias;
            string headline = WireNT8Bridge.LastHeadline;
            string[] triggers = WireNT8Bridge.MatchedTriggers;

            Brush bgBrush;
            Brush borderBrush;
            Brush textBrush = Brushes.White;

            var sb = new StringBuilder();
            sb.AppendLine("WIRE — Macro Sentiment Shield");

            if (hasAuthError)
            {
                bgBrush = Brushes.DarkRed;
                borderBrush = Brushes.OrangeRed;
                int code = WireNT8Bridge.LastAuthErrorCode;
                string errMsg = Truncate(WireNT8Bridge.LastAuthErrorMessage, 54);
                sb.AppendFormat(CultureInfo.InvariantCulture, "STATUS: AUTH ERROR ({0})", code);
                if (!string.IsNullOrEmpty(errMsg))
                {
                    sb.AppendLine();
                    sb.Append(errMsg);
                }
            }
            else if (!isConnected && cooldownSec <= 0)
            {
                bgBrush = Brushes.DimGray;
                borderBrush = FailClosed ? Brushes.OrangeRed : Brushes.Silver;
                string modeLabel = FailClosed ? "FailClosed - Blocked" : "FailOpen";
                sb.AppendFormat(CultureInfo.InvariantCulture, "STATUS: OFFLINE ({0})", modeLabel);
                if (!_bridgeAcquired && WireNT8Bridge.RefCount == 0)
                {
                    sb.AppendLine();
                    sb.Append("Set WireApiKey or WIRE_API_KEY env var");
                }
            }
            else if (!isSafe)
            {
                bgBrush = Brushes.DarkRed;
                borderBrush = Brushes.Red;
                sb.AppendFormat(
                    CultureInfo.InvariantCulture,
                    "STATUS: LOCKOUT ({0})",
                    FormatCountdown(cooldownSec));

                if (triggers != null && triggers.Length > 0)
                {
                    sb.AppendLine();
                    sb.Append("Trigger: ");
                    sb.Append(Truncate(string.Join(", ", triggers), 48));
                }

                if (ShowHeadline && !string.IsNullOrEmpty(headline))
                {
                    sb.AppendLine();
                    sb.Append(Truncate(headline, 58));
                }
            }
            else if (isPaused)
            {
                bgBrush = Brushes.DarkGoldenrod;
                borderBrush = Brushes.Gold;
                sb.Append("STATUS: PAUSED (BYPASS ACTIVE)");
                if (!string.IsNullOrEmpty(pausedUntil))
                {
                    sb.AppendLine();
                    sb.Append("Until: ");
                    sb.Append(Truncate(pausedUntil, 32));
                }
                sb.AppendLine();
                sb.AppendFormat(CultureInfo.InvariantCulture, "Trading: ALLOWED | Bias: {0:+0.00;-0.00;0.00}", bias);
            }
            else
            {
                bgBrush = Brushes.DarkGreen;
                borderBrush = Brushes.LimeGreen;
                sb.AppendFormat(
                    CultureInfo.InvariantCulture,
                    "STATUS: GREEN | Bias: {0:+0.00;-0.00;0.00}",
                    bias);

                if (ShowHeadline && !string.IsNullOrEmpty(headline))
                {
                    sb.AppendLine();
                    sb.Append(Truncate(headline, 58));
                }
            }

            SimpleFont font = _hudFont ?? new SimpleFont("Consolas", Math.Max(8, FontSize)) { Bold = true };
            Draw.TextFixed(
                this,
                HudTag,
                sb.ToString(),
                HudPosition,
                textBrush,
                font,
                borderBrush,
                bgBrush,
                BackgroundOpacity
            );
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

        private static string FormatCountdown(int seconds)
        {
            if (seconds <= 0) return "ACTIVE";
            int mins = seconds / 60;
            int secs = seconds % 60;
            return string.Format(CultureInfo.InvariantCulture, "{0:00}:{1:00} ({2}s)", mins, secs, seconds);
        }

        private static string Truncate(string text, int maxLen)
        {
            if (string.IsNullOrEmpty(text)) return string.Empty;
            string cleaned = text.Replace("\r", " ").Replace("\n", " ").Trim();
            if (cleaned.Length <= maxLen) return cleaned;
            return cleaned.Substring(0, Math.Max(1, maxLen - 3)) + "...";
        }
    }
}
