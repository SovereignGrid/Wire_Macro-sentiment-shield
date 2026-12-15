// ==============================================================================
// WIRE — Macro Sentiment Shield & Circuit-Breaker API
// NinjaTrader 8 Shared Connection Bridge (Thin Layer Over WireClient.cs)
// ==============================================================================
// PURPOSE:
//   Multiple NinjaTrader 8 charts, indicators (WireStatusHUD), and strategies
//   running inside the same NT8 desktop process MUST share a single WebSocket
//   session so you never exceed your WIRE concurrent-connection allowance
//   (Standard: 2 sessions, Pro: 5 sessions -> WS close 4009).
//
// INSTALLATION IN NINJATRADER 8:
//   Option A (Recommended): Import WIRE_NinjaTrader8_AddOn.zip via
//     Control Center -> Tools -> Import -> NinjaScript Add-On...
//   Option B (Manual): Copy WireClient.cs and WireNT8Bridge.cs into:
//     Documents\NinjaTrader 8\bin\Custom\AddOns\
//     and compile NinjaScript (F5 in NinjaScript Editor).
// ==============================================================================

using System;
using System.Threading;
using System.Threading.Tasks;

namespace WireSdk.NinjaTrader8
{
    /// <summary>
    /// Thread-safe, reference-counted singleton bridge over <see cref="WireClient"/>
    /// for NinjaTrader 8 AddOns, Indicators, and Strategies.
    /// </summary>
    public static class WireNT8Bridge
    {
        private static readonly object _bridgeLock = new object();
        private static WireClient _sharedClient;
        private static int _refCount;

        public static event EventHandler<WireConnectionInfo> OnConnected;
        public static event EventHandler<string> OnDisconnected;
        public static event EventHandler<WireMacroEvent> OnShockAlert;
        public static event EventHandler<WireStateSnapshot> OnStateChanged;
        public static event EventHandler<WireCooldownClearedEvent> OnCooldownCleared;
        public static event EventHandler<WireAuthErrorEventArgs> OnAuthError;
        public static event EventHandler<WireAuthErrorEventArgs> OnConnectionLimitExceeded;

        /// <summary>
        /// Number of active NinjaTrader 8 scripts currently sharing the WIRE session.
        /// </summary>
        public static int RefCount
        {
            get
            {
                lock (_bridgeLock) { return _refCount; }
            }
        }

        /// <summary>
        /// Acquires a reference to the shared WIRE WebSocket client (starts on first Acquire).
        /// Always pair with <see cref="Release"/> in State.Terminated.
        /// </summary>
        public static void Acquire(
            string apiKey,
            string baseUrl = WireClientOptions.DefaultBaseUrl,
            WireFailMode failMode = WireFailMode.Open,
            WireAuthHeaderMode authHeaderMode = WireAuthHeaderMode.Bearer)
        {
            if (string.IsNullOrWhiteSpace(apiKey))
                throw new ArgumentException("WIRE API key is required.", nameof(apiKey));

            lock (_bridgeLock)
            {
                if (_sharedClient == null)
                {
                    var options = new WireClientOptions
                    {
                        ApiKey = apiKey.Trim(),
                        BaseUrl = string.IsNullOrWhiteSpace(baseUrl)
                            ? WireClientOptions.DefaultBaseUrl
                            : baseUrl.Trim(),
                        FailMode = failMode,
                        AuthHeaderMode = authHeaderMode,
                        Transport = WireTransport.WebSocket,
                        StopOnConnectionLimit = true
                    };

                    _sharedClient = new WireClient(options);
                    _sharedClient.OnConnected += HandleConnected;
                    _sharedClient.OnDisconnected += HandleDisconnected;
                    _sharedClient.OnShockAlert += HandleShockAlert;
                    _sharedClient.OnStateChanged += HandleStateChanged;
                    _sharedClient.OnCooldownCleared += HandleCooldownCleared;
                    _sharedClient.OnAuthError += HandleAuthError;
                    _sharedClient.OnConnectionLimitExceeded += HandleConnectionLimitExceeded;
                    _sharedClient.Start();
                }
                _refCount++;
            }
        }

        /// <summary>
        /// Releases a chart/strategy reference; cleanly disposes the shared connection when count reaches zero.
        /// </summary>
        public static void Release()
        {
            WireClient toDispose = null;
            lock (_bridgeLock)
            {
                if (_refCount > 0) _refCount--;
                if (_refCount == 0 && _sharedClient != null)
                {
                    toDispose = _sharedClient;
                    _sharedClient = null;
                }
            }

            if (toDispose != null)
            {
                toDispose.OnConnected -= HandleConnected;
                toDispose.OnDisconnected -= HandleDisconnected;
                toDispose.OnShockAlert -= HandleShockAlert;
                toDispose.OnStateChanged -= HandleStateChanged;
                toDispose.OnCooldownCleared -= HandleCooldownCleared;
                toDispose.OnAuthError -= HandleAuthError;
                toDispose.OnConnectionLimitExceeded -= HandleConnectionLimitExceeded;
                toDispose.Dispose();
            }
        }

        /// <summary>
        /// O(1) order-entry gate check (zero network or disk I/O). Safe to call on every OnBarUpdate/OnMarketData tick.
        /// Remains true during soft bypass when <see cref="ShieldPaused"/> is true.
        /// </summary>
        public static bool IsTradingSafe
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? true : client.IsTradingSafe;
            }
        }

        /// <summary>
        /// True when WIRE soft bypass pause is active (IsTradingSafe remains true).
        /// </summary>
        public static bool ShieldPaused
        {
            get
            {
                WireClient client = GetClient();
                return client != null && client.ShieldPaused;
            }
        }

        /// <summary>
        /// ISO-8601 UTC timestamp indicating when the current soft bypass pause ends, or empty when not paused.
        /// </summary>
        public static string PausedUntil
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? string.Empty : client.PausedUntil;
            }
        }

        /// <summary>
        /// Current high-level status: GREEN_CLEAR, RED_LOCKOUT, PAUSED, OFFLINE, or AUTH_ERROR.
        /// </summary>
        public static string CurrentStatus
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? "OFFLINE" : client.CurrentStatus;
            }
        }

        /// <summary>
        /// Remaining seconds on an active RED_LOCKOUT cooldown (0 when clear or paused).
        /// </summary>
        public static int CooldownRemainingSeconds
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? 0 : client.CooldownRemainingSeconds;
            }
        }

        public static string LastHeadline
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? string.Empty : client.LastHeadline;
            }
        }

        public static string[] MatchedTriggers
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? new string[0] : client.MatchedTriggers;
            }
        }

        public static double DirectionalBias
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? 0.0 : client.DirectionalBias;
            }
        }

        public static bool IsConnected
        {
            get
            {
                WireClient client = GetClient();
                return client != null && client.IsConnected;
            }
        }

        public static bool IsHydrated
        {
            get
            {
                WireClient client = GetClient();
                return client != null && client.IsHydrated;
            }
        }

        public static bool HasAuthError
        {
            get
            {
                WireClient client = GetClient();
                return client != null && client.HasAuthError;
            }
        }

        public static int LastAuthErrorCode
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? 0 : client.LastAuthErrorCode;
            }
        }

        public static string LastAuthErrorMessage
        {
            get
            {
                WireClient client = GetClient();
                return client == null ? string.Empty : client.LastAuthErrorMessage;
            }
        }

        public static WireStateSnapshot GetCachedState()
        {
            WireClient client = GetClient();
            return client == null
                ? new WireStateSnapshot { TradingAllowed = true, Status = "GREEN_CLEAR" }
                : client.GetCachedState();
        }

        /// <summary>
        /// Fetches recent RED_LOCKOUT events via GET /v1/logs?status=RED_LOCKOUT&amp;limit={limit}
        /// with graceful client-side filtering for WIRE v3.1.0 compatibility.
        /// </summary>
        public static Task<WireLogEntry[]> GetLockoutsAsync(
            int limit = 10,
            CancellationToken ct = default(CancellationToken))
        {
            WireClient client = GetClient();
            if (client == null)
            {
                return Task.FromResult(new WireLogEntry[0]);
            }
            return client.GetLockoutsAsync(limit, ct);
        }

        private static WireClient GetClient()
        {
            lock (_bridgeLock) { return _sharedClient; }
        }

        private static void HandleConnected(object sender, WireConnectionInfo info)
        {
            EventHandler<WireConnectionInfo> handler = OnConnected;
            if (handler != null) { try { handler(sender, info); } catch { } }
        }

        private static void HandleDisconnected(object sender, string reason)
        {
            EventHandler<string> handler = OnDisconnected;
            if (handler != null) { try { handler(sender, reason); } catch { } }
        }

        private static void HandleShockAlert(object sender, WireMacroEvent ev)
        {
            EventHandler<WireMacroEvent> handler = OnShockAlert;
            if (handler != null) { try { handler(sender, ev); } catch { } }
        }

        private static void HandleStateChanged(object sender, WireStateSnapshot snap)
        {
            EventHandler<WireStateSnapshot> handler = OnStateChanged;
            if (handler != null) { try { handler(sender, snap); } catch { } }
        }

        private static void HandleCooldownCleared(object sender, WireCooldownClearedEvent ev)
        {
            EventHandler<WireCooldownClearedEvent> handler = OnCooldownCleared;
            if (handler != null) { try { handler(sender, ev); } catch { } }
        }

        private static void HandleAuthError(object sender, WireAuthErrorEventArgs args)
        {
            EventHandler<WireAuthErrorEventArgs> handler = OnAuthError;
            if (handler != null) { try { handler(sender, args); } catch { } }
        }

        private static void HandleConnectionLimitExceeded(object sender, WireAuthErrorEventArgs args)
        {
            EventHandler<WireAuthErrorEventArgs> handler = OnConnectionLimitExceeded;
            if (handler != null) { try { handler(sender, args); } catch { } }
        }
    }
}
