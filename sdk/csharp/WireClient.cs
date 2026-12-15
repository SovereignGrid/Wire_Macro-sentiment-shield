// ==============================================================================
// WIRE — Macro Sentiment Shield & Circuit-Breaker API
// C# / .NET Core Subscriber SDK (Zero External Dependencies)
// ==============================================================================
// Target Compatibility:
//   - .NET Standard 2.0 (cTrader, Quantower, QuantConnect, IBKR C#)
//   - .NET Framework 4.8+ (NinjaTrader 8, MultiCharts .NET)
//   - .NET 6 / .NET 7 / .NET 8+
//   - Strict C# 7.3 syntax (zero external NuGet packages required)
//
// Protocol Coverage (WIRE /v1/*):
//   - WS   : wss://wire.sovereigngrid.app/v1/ws (header auth, ping/pong watchdog,
//            exponential backoff + jitter, close codes 1008/4001/4003/4009)
//   - SSE  : https://wire.sovereigngrid.app/v1/stream (header auth, 15s heartbeats,
//            HTTP 429 Retry-After & X-WIRE-Error-Code: 4009)
//   - REST : /v1/status, /v1/logs (including GetLockoutsAsync with v3.1.0 fallback)
//   - Events: connection_established, state_snapshot, macro_event,
//             cooldown_cleared, heartbeat, pong, auth_revoked (4003),
//             auth_error (1008/4001/4003), connection_limit_exceeded (4009)
//   - Soft Bypass Metadata: shield_paused & paused_until (keeps IsTradingSafe true)
// ==============================================================================

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace WireSdk
{
    public enum WireFailMode
    {
        /// <summary>Allow trading when disconnected or unhydrated (still honors known active lockouts).</summary>
        Open = 0,
        /// <summary>Block trading whenever disconnected, unhydrated, or after fatal auth rejection.</summary>
        Closed = 1
    }

    public enum WireTransport
    {
        WebSocket = 0,
        ServerSentEvents = 1
    }

    public enum WireAuthHeaderMode
    {
        Bearer = 0,
        XApiKey = 1
    }

    public sealed class WireClientOptions
    {
        public const string DefaultBaseUrl = "https://wire.sovereigngrid.app";
        public const string DefaultWebSocketUrl = "wss://wire.sovereigngrid.app/v1/ws";

        public string BaseUrl { get; set; } = DefaultBaseUrl;
        /// <summary>Optional explicit WebSocket URL override (defaults to BaseUrl + /v1/ws).</summary>
        public string WebSocketUrl { get; set; } = string.Empty;
        public string ApiKey { get; set; } = string.Empty;
        public WireFailMode FailMode { get; set; } = WireFailMode.Open;
        public WireAuthHeaderMode AuthHeaderMode { get; set; } = WireAuthHeaderMode.Bearer;
        public WireTransport Transport { get; set; } = WireTransport.WebSocket;
        public double ReconnectBaseDelaySeconds { get; set; } = 1.0;
        public double ReconnectMaxDelaySeconds { get; set; } = 30.0;
        public int KeepAliveIntervalSeconds { get; set; } = 20;
        public int KeepAliveTimeoutSeconds { get; set; } = 45;
        public int RestTimeoutSeconds { get; set; } = 10;
        public bool StopOnConnectionLimit { get; set; } = true;
    }

    public sealed class WireConnectionInfo
    {
        public string Transport { get; set; } = "ws";
        public string Subscriber { get; set; } = string.Empty;
        public string Plan { get; set; } = string.Empty;
        public int MaxConnections { get; set; }
        public int ActiveConnections { get; set; }
        public string Timestamp { get; set; } = string.Empty;
        public string Server { get; set; } = string.Empty;
        public string ApiVersion { get; set; } = "v1";
    }

    public sealed class WireStateSnapshot
    {
        public bool TradingAllowed { get; set; }
        public string Status { get; set; } = "GREEN_CLEAR";
        public bool ShockAlert { get; set; }
        public int CooldownRemainingSeconds { get; set; }
        public double DirectionalBias { get; set; }
        public string LastHeadline { get; set; } = string.Empty;
        public string[] MatchedTriggers { get; set; } = new string[0];
        public string LastUpdatedUtc { get; set; } = string.Empty;
        public string LastUpdatedNy { get; set; } = string.Empty;
        public string Timestamp { get; set; } = string.Empty;
        public string Subscriber { get; set; } = string.Empty;
        public string Plan { get; set; } = string.Empty;
        public string Server { get; set; } = string.Empty;
        public string ApiVersion { get; set; } = "v1";
        public bool IsHydrated { get; set; }
        public bool ShieldPaused { get; set; }
        public string PausedUntil { get; set; } = string.Empty;

        /// <summary>Effective UI/gate status: PAUSED when ShieldPaused is true, otherwise Status (GREEN_CLEAR or RED_LOCKOUT).</summary>
        public string EffectiveStatus
        {
            get { return ShieldPaused ? "PAUSED" : Status; }
        }
    }

    public sealed class WireMacroEvent
    {
        public string Timestamp { get; set; } = string.Empty;
        public string TimestampNy { get; set; } = string.Empty;
        public string Headline { get; set; } = string.Empty;
        public double DirectionalBias { get; set; }
        public bool ShockAlert { get; set; }
        public bool TradingAllowed { get; set; }
        public string Status { get; set; } = "GREEN_CLEAR";
        public int CooldownSeconds { get; set; }
        public int CooldownRemainingSeconds { get; set; }
        public string[] MatchedTriggers { get; set; } = new string[0];
        public string Source { get; set; } = "rss";
        public string Server { get; set; } = string.Empty;
        public bool ShieldPaused { get; set; }
        public string PausedUntil { get; set; } = string.Empty;

        /// <summary>Effective UI/gate status: PAUSED when ShieldPaused is true, otherwise Status (GREEN_CLEAR or RED_LOCKOUT).</summary>
        public string EffectiveStatus
        {
            get { return ShieldPaused ? "PAUSED" : Status; }
        }
    }

    public sealed class WireCooldownClearedEvent
    {
        public string Timestamp { get; set; } = string.Empty;
        public string TimestampNy { get; set; } = string.Empty;
        public bool TradingAllowed { get; set; } = true;
        public string Status { get; set; } = "GREEN_CLEAR";
        public bool ShockAlert { get; set; }
        public int CooldownRemainingSeconds { get; set; }
        public string Reason { get; set; } = "admin_override";
        public string ClearedBy { get; set; } = "admin";
        public string Server { get; set; } = string.Empty;
        public bool ShieldPaused { get; set; }
        public string PausedUntil { get; set; } = string.Empty;

        /// <summary>Effective UI/gate status: PAUSED when ShieldPaused is true, otherwise Status (GREEN_CLEAR or RED_LOCKOUT).</summary>
        public string EffectiveStatus
        {
            get { return ShieldPaused ? "PAUSED" : Status; }
        }
    }

    public sealed class WireAuthErrorEventArgs : EventArgs
    {
        public int Code { get; set; }
        public string Message { get; set; } = string.Empty;
        public bool IsConnectionLimit { get; set; }
        public int RetryAfterSeconds { get; set; }
    }

    public sealed class WireLogEntry
    {
        public int? Id { get; set; }
        public string TimestampUtc { get; set; } = string.Empty;
        public string TimestampNy { get; set; } = string.Empty;
        public string Status { get; set; } = "UNKNOWN";
        public bool ShockAlert { get; set; }
        public string TriggerFamily { get; set; } = string.Empty;
        public int CooldownSeconds { get; set; }
        public double DirectionalBias { get; set; }
        public string Headline { get; set; } = string.Empty;
        public string[] MatchedTriggers { get; set; } = new string[0];
        public string Source { get; set; } = "rss";
        public string SourceDomain { get; set; } = string.Empty;
        public string Raw { get; set; } = string.Empty;
    }

    public sealed class WireLogsResponse
    {
        public string Timestamp { get; set; } = string.Empty;
        public int TotalLoggedEvents { get; set; }
        public int ReturnedCount { get; set; }
        public WireLogEntry[] Events { get; set; } = new WireLogEntry[0];
        public string[] Logs { get; set; } = new string[0];
        public string Server { get; set; } = string.Empty;
    }

    public class WireApiException : Exception
    {
        public int Code { get; private set; }
        public int RetryAfterSeconds { get; private set; }

        public WireApiException(string message, int code, int retryAfterSeconds = 0)
            : base(message)
        {
            Code = code;
            RetryAfterSeconds = retryAfterSeconds;
        }
    }

    /// <summary>
    /// Thread-safe, zero-dependency subscriber client for WIRE — Macro Sentiment Shield &amp; Circuit-Breaker API.
    /// </summary>
    public sealed class WireClient : IDisposable
    {
        private readonly WireClientOptions _options;
        private readonly string _httpBaseUrl;
        private readonly string _wsUrl;
        private readonly string _sseUrl;
        private readonly HttpClient _httpClient;
        private readonly object _stateLock = new object();
        private readonly Random _jitterRng = new Random();

        private CancellationTokenSource _cts;
        private Task _runnerTask;
        private readonly ManualResetEventSlim _readySignal = new ManualResetEventSlim(false);
        private bool _disposed;

        // Protected by _stateLock
        private bool _connected;
        private bool _hydrated;
        private bool _fatalStopped;
        private bool _hasAuthError;
        private int _lastAuthErrorCode;
        private string _lastAuthErrorMessage = string.Empty;
        private bool _tradingAllowed;
        private bool _shockAlert;
        private bool _shieldPaused;
        private string _pausedUntil = string.Empty;
        private DateTime _cooldownExpiryUtc = DateTime.MinValue;
        private double _directionalBias;
        private string _lastHeadline = string.Empty;
        private string[] _matchedTriggers = new string[0];
        private string _lastUpdatedUtc = string.Empty;
        private string _lastUpdatedNy = string.Empty;
        private string _timestamp = string.Empty;
        private string _subscriber = string.Empty;
        private string _plan = string.Empty;
        private string _server = string.Empty;
        private DateTime _lastActivityUtc = DateTime.UtcNow;

        // Typed subscriber events
        public event EventHandler<WireConnectionInfo> OnConnected;
        public event EventHandler<string> OnDisconnected;
        public event EventHandler<WireMacroEvent> OnMacroEvent;
        public event EventHandler<WireMacroEvent> OnShockAlert;
        public event EventHandler<WireStateSnapshot> OnStateChanged;
        public event EventHandler<WireCooldownClearedEvent> OnCooldownCleared;
        public event EventHandler<WireAuthErrorEventArgs> OnAuthError;
        public event EventHandler<WireAuthErrorEventArgs> OnConnectionLimitExceeded;

        static WireClient()
        {
            // Enforce TLS 1.2+ on .NET Framework 4.8 (NinjaTrader 8 / MultiCharts .NET).
            // Safe no-op on .NET 6-8+ where OS TLS policy handles TLS 1.2 / 1.3 natively.
            try
            {
                ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            }
            catch
            {
                // Ignored on runtimes where OS handles TLS policy automatically
            }
        }

        public WireClient(WireClientOptions options)
        {
            if (options == null) throw new ArgumentNullException(nameof(options));
            if (string.IsNullOrWhiteSpace(options.ApiKey))
                throw new ArgumentException("ApiKey must be a non-empty string.", nameof(options));

            _options = options;
            _httpBaseUrl = NormalizeHttpBase(options.BaseUrl);
            _wsUrl = !string.IsNullOrWhiteSpace(options.WebSocketUrl)
                ? options.WebSocketUrl.Trim()
                : DeriveWsUrl(_httpBaseUrl, "/v1/ws");
            _sseUrl = _httpBaseUrl + "/v1/stream";
            _tradingAllowed = (options.FailMode == WireFailMode.Open);

            _httpClient = new HttpClient
            {
                Timeout = TimeSpan.FromSeconds(Math.Max(1, options.RestTimeoutSeconds))
            };
        }

        public WireClient(
            string apiKey,
            string baseUrl = WireClientOptions.DefaultBaseUrl,
            WireFailMode failMode = WireFailMode.Open)
            : this(new WireClientOptions
            {
                ApiKey = apiKey,
                BaseUrl = baseUrl,
                FailMode = failMode
            })
        {
        }

        public string BaseUrl { get { return _httpBaseUrl; } }
        public string WebSocketUrl { get { return _wsUrl; } }
        public string StreamUrl { get { return _sseUrl; } }
        public WireFailMode FailMode { get { return _options.FailMode; } }

        public bool IsConnected
        {
            get { lock (_stateLock) { return _connected; } }
        }

        public bool IsHydrated
        {
            get { lock (_stateLock) { return _hydrated; } }
        }

        public bool HasAuthError
        {
            get { lock (_stateLock) { return _hasAuthError; } }
        }

        public int LastAuthErrorCode
        {
            get { lock (_stateLock) { return _lastAuthErrorCode; } }
        }

        public string LastAuthErrorMessage
        {
            get { lock (_stateLock) { return _lastAuthErrorMessage; } }
        }

        /// <summary>
        /// True when WIRE soft bypass pause is active (IsTradingSafe remains true).
        /// </summary>
        public bool ShieldPaused
        {
            get { lock (_stateLock) { return _shieldPaused; } }
        }

        /// <summary>
        /// ISO-8601 UTC timestamp indicating when the current soft bypass pause ends, or empty when not paused.
        /// </summary>
        public string PausedUntil
        {
            get { lock (_stateLock) { return _pausedUntil; } }
        }

        public int CooldownRemainingSeconds
        {
            get { lock (_stateLock) { return RefreshTimerLocked(); } }
        }

        public double DirectionalBias
        {
            get { lock (_stateLock) { return _directionalBias; } }
        }

        public string LastHeadline
        {
            get { lock (_stateLock) { return _lastHeadline; } }
        }

        public string[] MatchedTriggers
        {
            get { lock (_stateLock) { return (string[])_matchedTriggers.Clone(); } }
        }

        /// <summary>
        /// O(1) order-entry gate check with zero network or disk I/O.
        /// Returns true if safe to trade (including during soft bypass when ShieldPaused is true),
        /// or false during active RED_LOCKOUT or fail-closed disconnect/auth error.
        /// </summary>
        public bool IsTradingSafe
        {
            get
            {
                lock (_stateLock)
                {
                    int remaining = RefreshTimerLocked();
                    return ComputeEffectiveAllowedLocked(remaining);
                }
            }
        }

        /// <summary>
        /// High-level client status string for dashboards and HUDs:
        /// AUTH_ERROR, OFFLINE, PAUSED, RED_LOCKOUT, or GREEN_CLEAR.
        /// </summary>
        public string CurrentStatus
        {
            get
            {
                lock (_stateLock)
                {
                    int remaining = RefreshTimerLocked();
                    if (_hasAuthError) return "AUTH_ERROR";
                    if (!_connected)
                    {
                        return (!_shieldPaused && !_tradingAllowed && remaining > 0)
                            ? "RED_LOCKOUT"
                            : "OFFLINE";
                    }
                    if (_shieldPaused) return "PAUSED";
                    bool allowed = ComputeEffectiveAllowedLocked(remaining);
                    return allowed ? "GREEN_CLEAR" : "RED_LOCKOUT";
                }
            }
        }

        public WireStateSnapshot GetCachedState()
        {
            lock (_stateLock)
            {
                return BuildSnapshotLocked();
            }
        }

        /// <summary>
        /// Starts the background WebSocket or SSE listener (idempotent).
        /// </summary>
        public void Start()
        {
            lock (_stateLock)
            {
                if (_disposed) throw new ObjectDisposedException(nameof(WireClient));
                if (_runnerTask != null && !_runnerTask.IsCompleted) return;

                _fatalStopped = false;
                _hasAuthError = false;
                _lastAuthErrorCode = 0;
                _lastAuthErrorMessage = string.Empty;
                _readySignal.Reset();
                _cts = new CancellationTokenSource();
                CancellationToken token = _cts.Token;

                if (_options.Transport == WireTransport.ServerSentEvents)
                {
                    _runnerTask = Task.Run(() => SseLoopAsync(token), token);
                }
                else
                {
                    _runnerTask = Task.Run(() => WebSocketLoopAsync(token), token);
                }
            }
        }

        /// <summary>
        /// Waits until initial state_snapshot is hydrated (or fatal auth/cap error arrives).
        /// </summary>
        public bool WaitUntilReady(int timeoutMilliseconds = 10000)
        {
            _readySignal.Wait(Math.Max(100, timeoutMilliseconds));
            lock (_stateLock)
            {
                return _hydrated;
            }
        }

        /// <summary>
        /// Stops the background listener cleanly.
        /// </summary>
        public void Stop()
        {
            CancellationTokenSource cts;
            Task runner;
            lock (_stateLock)
            {
                cts = _cts;
                runner = _runnerTask;
                _cts = null;
                _runnerTask = null;
                _connected = false;
            }

            if (cts != null)
            {
                try { cts.Cancel(); } catch { }
            }

            if (runner != null)
            {
                try { runner.Wait(3000); } catch { }
            }

            if (cts != null)
            {
                try { cts.Dispose(); } catch { }
            }
        }

        public void Dispose()
        {
            lock (_stateLock)
            {
                if (_disposed) return;
                _disposed = true;
            }
            Stop();
            try { _httpClient.Dispose(); } catch { }
            try { _readySignal.Dispose(); } catch { }
        }

        // ----------------------------------------------------------------------
        // REST Endpoints: GET /v1/status & GET /v1/logs
        // ----------------------------------------------------------------------
        public async Task<WireStateSnapshot> GetStatusAsync(CancellationToken ct = default(CancellationToken))
        {
            using (var req = CreateAuthorizedRequest(HttpMethod.Get, _httpBaseUrl + "/v1/status"))
            using (HttpResponseMessage resp = await _httpClient.SendAsync(req, ct).ConfigureAwait(false))
            {
                string body = await resp.Content.ReadAsStringAsync().ConfigureAwait(false);
                if (!resp.IsSuccessStatusCode)
                {
                    ThrowAndNotifyHttpError(resp, body);
                }

                Dictionary<string, object> dict = WireJson.ParseObject(body);
                WireStateSnapshot cachedSnap;
                bool changed;
                ApplyStateSnapshot(dict, out cachedSnap, out changed);
                if (changed) SafeInvoke(OnStateChanged, cachedSnap);
                return ParseAuthoritativeStatusSnapshot(dict);
            }
        }

        public async Task<WireLogsResponse> GetLogsAsync(
            int limit = 20,
            string status = null,
            CancellationToken ct = default(CancellationToken))
        {
            int bounded = Math.Max(1, Math.Min(500, limit));
            string url;
            if (!string.IsNullOrWhiteSpace(status))
            {
                url = _httpBaseUrl
                    + "/v1/logs?status=" + Uri.EscapeDataString(status.Trim())
                    + "&limit=" + bounded.ToString(CultureInfo.InvariantCulture);
            }
            else
            {
                url = _httpBaseUrl + "/v1/logs?limit=" + bounded.ToString(CultureInfo.InvariantCulture);
            }

            using (var req = CreateAuthorizedRequest(HttpMethod.Get, url))
            using (HttpResponseMessage resp = await _httpClient.SendAsync(req, ct).ConfigureAwait(false))
            {
                string body = await resp.Content.ReadAsStringAsync().ConfigureAwait(false);
                if (!resp.IsSuccessStatusCode)
                {
                    ThrowAndNotifyHttpError(resp, body);
                }

                Dictionary<string, object> dict = WireJson.ParseObject(body);
                return ParseLogsResponse(dict);
            }
        }

        /// <summary>
        /// Fetches recent RED_LOCKOUT events via GET /v1/logs?status=RED_LOCKOUT&amp;limit={limit}.
        /// Applies graceful client-side filtering (status == "RED_LOCKOUT" or shock_alert == true)
        /// and slices to limit for full backward compatibility with WIRE v3.1.0 servers.
        /// </summary>
        public async Task<WireLogEntry[]> GetLockoutsAsync(
            int limit = 10,
            CancellationToken ct = default(CancellationToken))
        {
            int bounded = Math.Max(1, Math.Min(500, limit));
            WireLogsResponse logsResp = await GetLogsAsync(bounded, "RED_LOCKOUT", ct).ConfigureAwait(false);
            if (logsResp == null || logsResp.Events == null || logsResp.Events.Length == 0)
            {
                return new WireLogEntry[0];
            }

            var filtered = new List<WireLogEntry>(Math.Min(bounded, logsResp.Events.Length));
            for (int i = 0; i < logsResp.Events.Length; i++)
            {
                WireLogEntry entry = logsResp.Events[i];
                if (entry == null) continue;
                bool isLockout = string.Equals(entry.Status, "RED_LOCKOUT", StringComparison.OrdinalIgnoreCase)
                    || entry.ShockAlert;
                if (isLockout)
                {
                    filtered.Add(entry);
                    if (filtered.Count >= bounded) break;
                }
            }
            return filtered.ToArray();
        }

        // ----------------------------------------------------------------------
        // WebSocket Loop (/v1/ws) with Ping/Pong Watchdog & Backoff+Jitter
        // ----------------------------------------------------------------------
        private async Task WebSocketLoopAsync(CancellationToken token)
        {
            int attempt = 0;

            while (!token.IsCancellationRequested)
            {
                attempt++;
                bool shouldStop = false;
                bool wasConnected = false;
                string disconnectReason = "connection_closed";

                using (var ws = new ClientWebSocket())
                {
                    try
                    {
                        ApplyAuthHeader(ws.Options);
                        ws.Options.KeepAliveInterval = TimeSpan.FromSeconds(Math.Max(5, _options.KeepAliveIntervalSeconds));

                        await ws.ConnectAsync(new Uri(_wsUrl), token).ConfigureAwait(false);
                        attempt = 0;
                        wasConnected = true;
                        MarkActivity();

                        using (var sessionCts = CancellationTokenSource.CreateLinkedTokenSource(token))
                        {
                            Task watchdogTask = Task.Run(() => WsKeepAliveWatchdogAsync(ws, sessionCts.Token), sessionCts.Token);
                            try
                            {
                                byte[] buffer = new byte[8192];
                                while (ws.State == WebSocketState.Open && !sessionCts.Token.IsCancellationRequested)
                                {
                                    string jsonText = await ReceiveFullTextMessageAsync(ws, buffer, sessionCts.Token).ConfigureAwait(false);
                                    if (jsonText == null)
                                    {
                                        int closeCode = ws.CloseStatus.HasValue ? (int)ws.CloseStatus.Value : 1000;
                                        string closeDesc = ws.CloseStatusDescription ?? string.Empty;
                                        shouldStop = HandleWsCloseCode(closeCode, closeDesc);
                                        disconnectReason = "ws_close_" + closeCode.ToString(CultureInfo.InvariantCulture);
                                        break;
                                    }

                                    MarkActivity();
                                    string directive = ProcessWireJsonFrame(jsonText);
                                    if (directive == "stop_auth")
                                    {
                                        shouldStop = true;
                                        disconnectReason = "auth_error";
                                        break;
                                    }
                                    if (directive == "stop_cap" && _options.StopOnConnectionLimit)
                                    {
                                        shouldStop = true;
                                        disconnectReason = "connection_limit_4009";
                                        break;
                                    }
                                }
                            }
                            finally
                            {
                                try { sessionCts.Cancel(); } catch { }
                                try { await watchdogTask.ConfigureAwait(false); } catch { }
                            }
                        }
                    }
                    catch (OperationCanceledException)
                    {
                        if (token.IsCancellationRequested)
                        {
                            shouldStop = true;
                            disconnectReason = "client_stopped";
                        }
                    }
                    catch (WebSocketException ex)
                    {
                        disconnectReason = ex.Message;
                    }
                    catch (Exception ex)
                    {
                        disconnectReason = ex.Message;
                    }
                    finally
                    {
                        bool notifyDisconnect = false;
                        WireStateSnapshot postDisconnectSnap = null;
                        lock (_stateLock)
                        {
                            if (_connected || wasConnected)
                            {
                                _connected = false;
                                notifyDisconnect = true;
                                postDisconnectSnap = BuildSnapshotLocked();
                            }
                        }
                        if (notifyDisconnect)
                        {
                            SafeInvoke(OnDisconnected, disconnectReason);
                            if (postDisconnectSnap != null)
                            {
                                SafeInvoke(OnStateChanged, postDisconnectSnap);
                            }
                        }
                    }
                }

                if (shouldStop || token.IsCancellationRequested) break;

                int delayMs = ComputeBackoffMs(attempt);
                try { await Task.Delay(delayMs, token).ConfigureAwait(false); }
                catch (OperationCanceledException) { break; }
            }
        }

        private async Task WsKeepAliveWatchdogAsync(ClientWebSocket ws, CancellationToken sessionToken)
        {
            int pingSec = Math.Max(5, _options.KeepAliveIntervalSeconds);
            int timeoutSec = Math.Max(pingSec + 10, _options.KeepAliveTimeoutSeconds);
            byte[] pingBytes = Encoding.UTF8.GetBytes("ping");

            while (!sessionToken.IsCancellationRequested && ws.State == WebSocketState.Open)
            {
                try
                {
                    await Task.Delay(TimeSpan.FromSeconds(pingSec), sessionToken).ConfigureAwait(false);
                }
                catch (OperationCanceledException)
                {
                    return;
                }

                if (sessionToken.IsCancellationRequested || ws.State != WebSocketState.Open) return;

                DateTime lastAct;
                lock (_stateLock) { lastAct = _lastActivityUtc; }

                if ((DateTime.UtcNow - lastAct).TotalSeconds > timeoutSec)
                {
                    // Stale connection detected: abort so outer reconnect loop takes over
                    try { ws.Abort(); } catch { }
                    return;
                }

                try
                {
                    await ws.SendAsync(
                        new ArraySegment<byte>(pingBytes),
                        WebSocketMessageType.Text,
                        true,
                        sessionToken
                    ).ConfigureAwait(false);
                }
                catch
                {
                    try { ws.Abort(); } catch { }
                    return;
                }
            }
        }

        private static async Task<string> ReceiveFullTextMessageAsync(
            ClientWebSocket ws,
            byte[] buffer,
            CancellationToken token)
        {
            using (var ms = new MemoryStream())
            {
                WebSocketReceiveResult result;
                do
                {
                    result = await ws.ReceiveAsync(new ArraySegment<byte>(buffer), token).ConfigureAwait(false);
                    if (result.MessageType == WebSocketMessageType.Close)
                    {
                        return null;
                    }
                    if (result.Count > 0)
                    {
                        ms.Write(buffer, 0, result.Count);
                    }
                } while (!result.EndOfMessage);

                return Encoding.UTF8.GetString(ms.ToArray());
            }
        }

        // ----------------------------------------------------------------------
        // SSE Loop (/v1/stream) with Heartbeat Watchdog & Backoff+Jitter
        // ----------------------------------------------------------------------
        private async Task SseLoopAsync(CancellationToken token)
        {
            int attempt = 0;

            using (var sseHttp = new HttpClient { Timeout = Timeout.InfiniteTimeSpan })
            {
                while (!token.IsCancellationRequested)
                {
                    attempt++;
                    bool shouldStop = false;
                    bool wasConnected = false;
                    int customDelayMs = 0;
                    string disconnectReason = "sse_closed";

                    try
                    {
                        using (var req = CreateAuthorizedRequest(HttpMethod.Get, _sseUrl))
                        {
                            req.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("text/event-stream"));
                            req.Headers.CacheControl = new CacheControlHeaderValue { NoCache = true };

                            using (HttpResponseMessage resp = await sseHttp.SendAsync(
                                req,
                                HttpCompletionOption.ResponseHeadersRead,
                                token).ConfigureAwait(false))
                            {
                                if (!resp.IsSuccessStatusCode)
                                {
                                    string errBody = await resp.Content.ReadAsStringAsync().ConfigureAwait(false);
                                    int status = (int)resp.StatusCode;
                                    string wireCode = GetHeaderValue(resp, "X-WIRE-Error-Code");
                                    int retryAfter = ParseRetryAfter(resp);

                                    if (status == 401 || status == 403)
                                    {
                                        EmitFatalAuth(status == 403 ? 4003 : 4001, ExtractErrorDetail(errBody, "SSE authentication rejected."));
                                        shouldStop = true;
                                        disconnectReason = "auth_error";
                                    }
                                    else if (status == 429 && wireCode == "4009")
                                    {
                                        EmitConnectionLimit(4009, ExtractErrorDetail(errBody, "Concurrent connection limit exceeded (4009)."), retryAfter);
                                        if (_options.StopOnConnectionLimit) shouldStop = true;
                                        disconnectReason = "connection_limit_4009";
                                    }
                                    else if (status == 429)
                                    {
                                        customDelayMs = Math.Max(1000, retryAfter * 1000);
                                        disconnectReason = "rate_limited_429";
                                    }
                                }
                                else
                                {
                                    attempt = 0;
                                    wasConnected = true;
                                    MarkActivity();

                                    using (Stream stream = await resp.Content.ReadAsStreamAsync().ConfigureAwait(false))
                                    using (var reader = new StreamReader(stream, Encoding.UTF8))
                                    {
                                        string eventName = null;
                                        var dataBuilder = new StringBuilder();

                                        while (!token.IsCancellationRequested)
                                        {
                                            string line = await ReadLineWithTimeoutAsync(
                                                reader,
                                                Math.Max(20, _options.KeepAliveTimeoutSeconds) * 1000,
                                                token).ConfigureAwait(false);

                                            if (line == null) break;
                                            MarkActivity();

                                            if (line.Length == 0)
                                            {
                                                if (dataBuilder.Length > 0)
                                                {
                                                    string rawJson = dataBuilder.ToString();
                                                    dataBuilder.Length = 0;
                                                    string directive = ProcessWireJsonFrame(rawJson, eventName);
                                                    eventName = null;

                                                    if (directive == "stop_auth")
                                                    {
                                                        shouldStop = true;
                                                        disconnectReason = "auth_revoked";
                                                        break;
                                                    }
                                                    if (directive == "stop_cap" && _options.StopOnConnectionLimit)
                                                    {
                                                        shouldStop = true;
                                                        disconnectReason = "connection_limit_4009";
                                                        break;
                                                    }
                                                }
                                                else
                                                {
                                                    eventName = null;
                                                }
                                                continue;
                                            }

                                            if (line[0] == ':') continue;
                                            if (line.StartsWith("event:", StringComparison.Ordinal))
                                            {
                                                eventName = line.Substring(6).Trim();
                                            }
                                            else if (line.StartsWith("data:", StringComparison.Ordinal))
                                            {
                                                if (dataBuilder.Length > 0) dataBuilder.Append('\n');
                                                dataBuilder.Append(line.Substring(5).TrimStart());
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    catch (OperationCanceledException)
                    {
                        if (token.IsCancellationRequested)
                        {
                            shouldStop = true;
                            disconnectReason = "client_stopped";
                        }
                    }
                    catch (Exception ex)
                    {
                        disconnectReason = ex.Message;
                    }
                    finally
                    {
                        bool notifyDisconnect = false;
                        WireStateSnapshot postDisconnectSnap = null;
                        lock (_stateLock)
                        {
                            if (_connected || wasConnected)
                            {
                                _connected = false;
                                notifyDisconnect = true;
                                postDisconnectSnap = BuildSnapshotLocked();
                            }
                        }
                        if (notifyDisconnect)
                        {
                            SafeInvoke(OnDisconnected, disconnectReason);
                            if (postDisconnectSnap != null)
                            {
                                SafeInvoke(OnStateChanged, postDisconnectSnap);
                            }
                        }
                    }

                    if (shouldStop || token.IsCancellationRequested) break;

                    int delayMs = customDelayMs > 0 ? customDelayMs : ComputeBackoffMs(attempt);
                    try { await Task.Delay(delayMs, token).ConfigureAwait(false); }
                    catch (OperationCanceledException) { break; }
                }
            }
        }

        private static async Task<string> ReadLineWithTimeoutAsync(
            StreamReader reader,
            int timeoutMs,
            CancellationToken token)
        {
            Task<string> readTask = reader.ReadLineAsync();
            Task delayTask = Task.Delay(timeoutMs, token);
            Task completed = await Task.WhenAny(readTask, delayTask).ConfigureAwait(false);
            if (completed == delayTask)
            {
                token.ThrowIfCancellationRequested();
                throw new TimeoutException("WIRE SSE stream idle heartbeat timeout.");
            }
            return await readTask.ConfigureAwait(false);
        }

        // ----------------------------------------------------------------------
        // Unified WIRE v1 Frame Processor (Publicly testable for offline unit checks)
        // ----------------------------------------------------------------------
        public string ProcessWireJsonFrame(string json, string sseEventHint = null)
        {
            if (string.IsNullOrWhiteSpace(json)) return null;

            Dictionary<string, object> dict;
            try
            {
                dict = WireJson.ParseObject(json);
            }
            catch
            {
                return null;
            }
            if (dict == null) return null;

            string evType = GetString(dict, "type");
            if (string.IsNullOrEmpty(evType) && !string.IsNullOrEmpty(sseEventHint))
            {
                evType = sseEventHint;
            }
            evType = (evType ?? string.Empty).Trim().ToLowerInvariant();

            if (evType == "connection_established")
            {
                var info = new WireConnectionInfo
                {
                    Transport = GetString(dict, "transport", "ws"),
                    Subscriber = GetString(dict, "subscriber"),
                    Plan = GetString(dict, "plan"),
                    MaxConnections = GetInt(dict, "max_connections", GetInt(dict, "max_ws_connections", 0)),
                    ActiveConnections = GetInt(dict, "active_connections", 0),
                    Timestamp = GetString(dict, "timestamp"),
                    Server = GetString(dict, "server"),
                    ApiVersion = GetString(dict, "api_version", "v1")
                };
                lock (_stateLock)
                {
                    _connected = true;
                    _hasAuthError = false;
                    _lastAuthErrorCode = 0;
                    _lastAuthErrorMessage = string.Empty;
                    _subscriber = info.Subscriber;
                    _plan = info.Plan;
                    _server = info.Server;
                }
                SafeInvoke(OnConnected, info);
                return null;
            }

            if (evType == "state_snapshot")
            {
                WireStateSnapshot snap;
                bool changed;
                ApplyStateSnapshot(dict, out snap, out changed);
                _readySignal.Set();
                SafeInvoke(OnStateChanged, snap);
                return null;
            }

            if (evType == "macro_event")
            {
                WireMacroEvent ev;
                WireStateSnapshot snap;
                bool changed;
                ApplyMacroEvent(dict, out ev, out snap, out changed);
                SafeInvoke(OnMacroEvent, ev);
                if (ev.ShockAlert || (!ev.TradingAllowed && !ev.ShieldPaused))
                {
                    SafeInvoke(OnShockAlert, ev);
                }
                if (changed)
                {
                    SafeInvoke(OnStateChanged, snap);
                }
                return null;
            }

            if (evType == "cooldown_cleared")
            {
                WireCooldownClearedEvent cleared;
                WireStateSnapshot snap;
                bool changed;
                ApplyCooldownCleared(dict, out cleared, out snap, out changed);
                SafeInvoke(OnCooldownCleared, cleared);
                if (changed)
                {
                    SafeInvoke(OnStateChanged, snap);
                }
                return null;
            }

            if (evType == "heartbeat" || evType == "pong")
            {
                return null;
            }

            if (evType == "auth_revoked" || evType == "auth_error")
            {
                int code = GetInt(dict, "code", evType == "auth_revoked" ? 4003 : 4001);
                string msg = GetString(dict, "message", "WIRE authentication rejected or revoked.");
                EmitFatalAuth(code, msg);
                return "stop_auth";
            }

            if (evType == "connection_limit_exceeded")
            {
                int code = GetInt(dict, "code", 4009);
                string msg = GetString(dict, "message", "Concurrent connection limit exceeded (4009).");
                EmitConnectionLimit(code, msg, 0);
                return "stop_cap";
            }

            return null;
        }

        // ----------------------------------------------------------------------
        // State Machine Helpers
        // ----------------------------------------------------------------------
        private void ApplyStateSnapshot(
            Dictionary<string, object> dict,
            out WireStateSnapshot snapshot,
            out bool stateChanged)
        {
            lock (_stateLock)
            {
                bool prevAllowed = ComputeEffectiveAllowedLocked(RefreshTimerLocked());
                bool prevPaused = _shieldPaused;
                bool allowed = GetBool(dict, "trading_allowed", true);
                bool paused = GetBool(dict, "shield_paused", false);
                string pausedUntil = paused ? GetString(dict, "paused_until") : string.Empty;
                int remaining = Math.Max(0, GetInt(dict, "cooldown_remaining_seconds", 0));

                _hydrated = true;
                _shieldPaused = paused;
                _pausedUntil = pausedUntil;
                _tradingAllowed = allowed;
                _shockAlert = GetBool(dict, "shock_alert", !allowed);
                _cooldownExpiryUtc = (!allowed && remaining > 0)
                    ? DateTime.UtcNow.AddSeconds(remaining)
                    : DateTime.MinValue;
                _directionalBias = GetDouble(dict, "directional_bias", 0.0);
                _lastHeadline = GetString(dict, "last_headline");
                _matchedTriggers = GetStringArray(dict, "matched_triggers");
                _lastUpdatedUtc = GetString(dict, "last_updated_utc");
                _lastUpdatedNy = GetString(dict, "last_updated_ny");
                _timestamp = GetString(dict, "timestamp");

                string sub = GetString(dict, "subscriber");
                if (!string.IsNullOrEmpty(sub)) _subscriber = sub;
                string plan = GetString(dict, "plan");
                if (!string.IsNullOrEmpty(plan)) _plan = plan;
                string srv = GetString(dict, "server");
                if (!string.IsNullOrEmpty(srv)) _server = srv;

                snapshot = BuildSnapshotLocked();
                stateChanged = (snapshot.TradingAllowed != prevAllowed) || (snapshot.ShieldPaused != prevPaused);
            }
        }

        private void ApplyMacroEvent(
            Dictionary<string, object> dict,
            out WireMacroEvent macroEvent,
            out WireStateSnapshot snapshot,
            out bool stateChanged)
        {
            bool shock = GetBool(dict, "shock_alert", false);
            bool hasPauseField = dict != null && dict.ContainsKey("shield_paused");
            bool pausedFromEvent = hasPauseField && GetBool(dict, "shield_paused", false);
            string pausedUntilFromEvent = pausedFromEvent ? GetString(dict, "paused_until") : string.Empty;
            bool allowed = GetBool(dict, "trading_allowed", !shock);
            int cdSec = Math.Max(0, GetInt(dict, "cooldown_seconds", 0));
            int cdRem = Math.Max(0, GetInt(dict, "cooldown_remaining_seconds", cdSec));

            macroEvent = new WireMacroEvent
            {
                Timestamp = GetString(dict, "timestamp"),
                TimestampNy = GetString(dict, "timestamp_ny"),
                Headline = GetString(dict, "headline"),
                DirectionalBias = GetDouble(dict, "directional_bias", 0.0),
                ShockAlert = shock,
                TradingAllowed = pausedFromEvent ? true : allowed,
                Status = GetString(dict, "status", (pausedFromEvent || allowed) ? "GREEN_CLEAR" : "RED_LOCKOUT"),
                CooldownSeconds = cdSec,
                CooldownRemainingSeconds = cdRem,
                MatchedTriggers = GetStringArray(dict, "matched_triggers"),
                Source = GetString(dict, "source", "rss"),
                Server = GetString(dict, "server"),
                ShieldPaused = pausedFromEvent,
                PausedUntil = pausedUntilFromEvent
            };

            lock (_stateLock)
            {
                bool prevAllowed = ComputeEffectiveAllowedLocked(RefreshTimerLocked());
                bool prevPaused = _shieldPaused;

                _hydrated = true;
                if (hasPauseField)
                {
                    _shieldPaused = pausedFromEvent;
                    _pausedUntil = pausedUntilFromEvent;
                }
                else
                {
                    macroEvent.ShieldPaused = _shieldPaused;
                    macroEvent.PausedUntil = _pausedUntil;
                }

                _directionalBias = macroEvent.DirectionalBias;
                if (!string.IsNullOrEmpty(macroEvent.Headline)) _lastHeadline = macroEvent.Headline;
                _lastUpdatedUtc = macroEvent.Timestamp;
                _lastUpdatedNy = macroEvent.TimestampNy;
                _timestamp = macroEvent.Timestamp;
                if (!string.IsNullOrEmpty(macroEvent.Server)) _server = macroEvent.Server;

                int rem = cdRem > 0 ? cdRem : cdSec;
                if (_shieldPaused)
                {
                    // Soft bypass active: preserve underlying lockout telemetry while ComputeEffectiveAllowedLocked returns true
                    _tradingAllowed = allowed;
                    _shockAlert = shock;
                    if (!allowed && rem > 0)
                    {
                        DateTime newExpiry = DateTime.UtcNow.AddSeconds(rem);
                        if (newExpiry > _cooldownExpiryUtc) _cooldownExpiryUtc = newExpiry;
                    }
                    else if (allowed)
                    {
                        _cooldownExpiryUtc = DateTime.MinValue;
                    }
                    if (macroEvent.MatchedTriggers.Length > 0) _matchedTriggers = macroEvent.MatchedTriggers;
                }
                else if (!allowed || (shock && rem > 0))
                {
                    _tradingAllowed = false;
                    _shockAlert = true;
                    if (rem > 0)
                    {
                        DateTime newExpiry = DateTime.UtcNow.AddSeconds(rem);
                        if (newExpiry > _cooldownExpiryUtc) _cooldownExpiryUtc = newExpiry;
                    }
                    if (macroEvent.MatchedTriggers.Length > 0) _matchedTriggers = macroEvent.MatchedTriggers;
                }
                else if (DateTime.UtcNow >= _cooldownExpiryUtc)
                {
                    _tradingAllowed = true;
                    _shockAlert = false;
                    _cooldownExpiryUtc = DateTime.MinValue;
                    _matchedTriggers = new string[0];
                }

                snapshot = BuildSnapshotLocked();
                stateChanged = (snapshot.TradingAllowed != prevAllowed) || (snapshot.ShieldPaused != prevPaused);
            }
        }

        private void ApplyCooldownCleared(
            Dictionary<string, object> dict,
            out WireCooldownClearedEvent cleared,
            out WireStateSnapshot snapshot,
            out bool stateChanged)
        {
            bool hasPauseField = dict != null && dict.ContainsKey("shield_paused");
            bool pausedFromEvent = hasPauseField && GetBool(dict, "shield_paused", false);
            string pausedUntilFromEvent = pausedFromEvent ? GetString(dict, "paused_until") : string.Empty;

            cleared = new WireCooldownClearedEvent
            {
                Timestamp = GetString(dict, "timestamp"),
                TimestampNy = GetString(dict, "timestamp_ny"),
                TradingAllowed = GetBool(dict, "trading_allowed", true),
                Status = GetString(dict, "status", "GREEN_CLEAR"),
                ShockAlert = GetBool(dict, "shock_alert", false),
                CooldownRemainingSeconds = Math.Max(0, GetInt(dict, "cooldown_remaining_seconds", 0)),
                Reason = GetString(dict, "reason", "admin_override"),
                ClearedBy = GetString(dict, "cleared_by", "admin"),
                Server = GetString(dict, "server"),
                ShieldPaused = pausedFromEvent,
                PausedUntil = pausedUntilFromEvent
            };

            lock (_stateLock)
            {
                bool prevAllowed = ComputeEffectiveAllowedLocked(RefreshTimerLocked());
                bool prevPaused = _shieldPaused;

                _hydrated = true;
                if (hasPauseField)
                {
                    _shieldPaused = pausedFromEvent;
                    _pausedUntil = pausedUntilFromEvent;
                }
                else
                {
                    cleared.ShieldPaused = _shieldPaused;
                    cleared.PausedUntil = _pausedUntil;
                }

                _tradingAllowed = true;
                _shockAlert = false;
                _cooldownExpiryUtc = DateTime.MinValue;
                _matchedTriggers = new string[0];
                if (!string.IsNullOrEmpty(cleared.Timestamp))
                {
                    _lastUpdatedUtc = cleared.Timestamp;
                    _timestamp = cleared.Timestamp;
                }
                if (!string.IsNullOrEmpty(cleared.TimestampNy)) _lastUpdatedNy = cleared.TimestampNy;
                if (!string.IsNullOrEmpty(cleared.Server)) _server = cleared.Server;

                snapshot = BuildSnapshotLocked();
                stateChanged = (snapshot.TradingAllowed != prevAllowed) || (snapshot.ShieldPaused != prevPaused);
            }
        }

        private int RefreshTimerLocked()
        {
            if (!_tradingAllowed && _cooldownExpiryUtc > DateTime.MinValue)
            {
                double diff = (_cooldownExpiryUtc - DateTime.UtcNow).TotalSeconds;
                if (diff <= 0.0)
                {
                    _tradingAllowed = true;
                    _shockAlert = false;
                    _cooldownExpiryUtc = DateTime.MinValue;
                    _matchedTriggers = new string[0];
                    return 0;
                }
                return (int)Math.Ceiling(diff);
            }
            return 0;
        }

        private bool ComputeEffectiveAllowedLocked(int remaining)
        {
            if (_fatalStopped || !_hydrated || !_connected)
            {
                // Still respect known active lockout unless soft bypass pause is active
                if (!_shieldPaused && !_tradingAllowed && remaining > 0) return false;
                return _options.FailMode == WireFailMode.Open;
            }
            if (_shieldPaused) return true;
            if (!_tradingAllowed && remaining > 0) return false;
            if (!_tradingAllowed && _cooldownExpiryUtc == DateTime.MinValue && _hydrated) return false;
            return _tradingAllowed;
        }

        private WireStateSnapshot BuildSnapshotLocked()
        {
            int rem = RefreshTimerLocked();
            bool allowed = ComputeEffectiveAllowedLocked(rem);
            return new WireStateSnapshot
            {
                TradingAllowed = allowed,
                Status = allowed ? "GREEN_CLEAR" : "RED_LOCKOUT",
                ShockAlert = _shockAlert && (_shieldPaused || rem > 0 || !_tradingAllowed),
                CooldownRemainingSeconds = _shieldPaused ? 0 : rem,
                DirectionalBias = _directionalBias,
                LastHeadline = _lastHeadline,
                MatchedTriggers = (string[])_matchedTriggers.Clone(),
                LastUpdatedUtc = _lastUpdatedUtc,
                LastUpdatedNy = _lastUpdatedNy,
                Timestamp = _timestamp,
                Subscriber = _subscriber,
                Plan = _plan,
                Server = _server,
                ApiVersion = "v1",
                IsHydrated = _hydrated,
                ShieldPaused = _shieldPaused,
                PausedUntil = _pausedUntil
            };
        }

        private bool HandleWsCloseCode(int closeCode, string reason)
        {
            if (closeCode == 4001 || closeCode == 4003 || closeCode == 1008)
            {
                EmitFatalAuth(closeCode, string.IsNullOrEmpty(reason) ? "WebSocket authentication rejected or revoked." : reason);
                return true;
            }
            if (closeCode == 4009)
            {
                EmitConnectionLimit(4009, string.IsNullOrEmpty(reason) ? "Concurrent connection limit exceeded (4009)." : reason, 0);
                return _options.StopOnConnectionLimit;
            }
            return false;
        }

        private void EmitFatalAuth(int code, string message)
        {
            WireStateSnapshot snap;
            lock (_stateLock)
            {
                _connected = false;
                _fatalStopped = true;
                _hasAuthError = true;
                _lastAuthErrorCode = code;
                _lastAuthErrorMessage = message ?? string.Empty;
                snap = BuildSnapshotLocked();
            }
            _readySignal.Set();
            SafeInvoke(OnAuthError, new WireAuthErrorEventArgs
            {
                Code = code,
                Message = message ?? string.Empty,
                IsConnectionLimit = false
            });
            SafeInvoke(OnStateChanged, snap);
        }

        private void EmitConnectionLimit(int code, string message, int retryAfterSeconds)
        {
            WireStateSnapshot snap;
            lock (_stateLock)
            {
                _connected = false;
                if (_options.StopOnConnectionLimit) _fatalStopped = true;
                _hasAuthError = true;
                _lastAuthErrorCode = code;
                _lastAuthErrorMessage = message ?? string.Empty;
                snap = BuildSnapshotLocked();
            }
            if (_options.StopOnConnectionLimit) _readySignal.Set();

            var args = new WireAuthErrorEventArgs
            {
                Code = code,
                Message = message ?? string.Empty,
                IsConnectionLimit = true,
                RetryAfterSeconds = retryAfterSeconds
            };
            SafeInvoke(OnConnectionLimitExceeded, args);
            SafeInvoke(OnAuthError, args);
            SafeInvoke(OnStateChanged, snap);
        }

        private void ThrowAndNotifyHttpError(HttpResponseMessage resp, string body)
        {
            int status = (int)resp.StatusCode;
            string detail = ExtractErrorDetail(body, "WIRE HTTP error " + status.ToString(CultureInfo.InvariantCulture));
            if (status == 401 || status == 403)
            {
                int wireCode = (status == 403) ? 4003 : 4001;
                EmitFatalAuth(wireCode, detail);
                throw new WireApiException(detail, wireCode);
            }
            if (status == 429)
            {
                string wireCode = GetHeaderValue(resp, "X-WIRE-Error-Code");
                int retryAfter = ParseRetryAfter(resp);
                if (wireCode == "4009")
                {
                    EmitConnectionLimit(4009, detail, retryAfter);
                    throw new WireApiException(detail, 4009, retryAfter);
                }
                throw new WireApiException(detail, 429, retryAfter);
            }
            throw new WireApiException(detail, status);
        }

        private HttpRequestMessage CreateAuthorizedRequest(HttpMethod method, string url)
        {
            var req = new HttpRequestMessage(method, url);
            string key = _options.ApiKey.Trim();
            if (_options.AuthHeaderMode == WireAuthHeaderMode.XApiKey)
            {
                req.Headers.Add("X-API-Key", key);
            }
            else
            {
                req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", key);
            }
            return req;
        }

        private void ApplyAuthHeader(ClientWebSocketOptions wsOptions)
        {
            string key = _options.ApiKey.Trim();
            if (_options.AuthHeaderMode == WireAuthHeaderMode.XApiKey)
            {
                wsOptions.SetRequestHeader("X-API-Key", key);
            }
            else
            {
                wsOptions.SetRequestHeader("Authorization", "Bearer " + key);
            }
        }

        private void MarkActivity()
        {
            lock (_stateLock) { _lastActivityUtc = DateTime.UtcNow; }
        }

        private int ComputeBackoffMs(int attempt)
        {
            double baseSec = Math.Max(0.2, _options.ReconnectBaseDelaySeconds);
            double maxSec = Math.Max(baseSec, _options.ReconnectMaxDelaySeconds);
            double exp = Math.Min(maxSec, baseSec * Math.Pow(2.0, Math.Max(0, attempt - 1)));
            double jitter;
            lock (_jitterRng) { jitter = _jitterRng.NextDouble() * exp * 0.25; }
            return (int)Math.Round(Math.Min(maxSec, exp + jitter) * 1000.0);
        }

        private void SafeInvoke<T>(EventHandler<T> handler, T arg)
        {
            if (handler == null) return;
            try { handler(this, arg); } catch { }
        }

        private static string NormalizeHttpBase(string baseUrl)
        {
            string cleaned = string.IsNullOrWhiteSpace(baseUrl)
                ? WireClientOptions.DefaultBaseUrl
                : baseUrl.Trim().TrimEnd('/');
            if (cleaned.StartsWith("wss://", StringComparison.OrdinalIgnoreCase))
                cleaned = "https://" + cleaned.Substring(6);
            else if (cleaned.StartsWith("ws://", StringComparison.OrdinalIgnoreCase))
                cleaned = "http://" + cleaned.Substring(5);

            if (cleaned.EndsWith("/v1/ws", StringComparison.OrdinalIgnoreCase))
                cleaned = cleaned.Substring(0, cleaned.Length - 6);
            else if (cleaned.EndsWith("/v1/stream", StringComparison.OrdinalIgnoreCase))
                cleaned = cleaned.Substring(0, cleaned.Length - 10);

            return cleaned.TrimEnd('/');
        }

        private static string DeriveWsUrl(string httpBase, string path)
        {
            if (httpBase.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
                return "wss://" + httpBase.Substring(8) + path;
            if (httpBase.StartsWith("http://", StringComparison.OrdinalIgnoreCase))
                return "ws://" + httpBase.Substring(7) + path;
            return "wss://" + httpBase + path;
        }

        private static string GetHeaderValue(HttpResponseMessage resp, string headerName)
        {
            IEnumerable<string> values;
            if (resp.Headers.TryGetValues(headerName, out values))
            {
                foreach (string v in values)
                {
                    if (!string.IsNullOrWhiteSpace(v)) return v.Trim();
                }
            }
            return string.Empty;
        }

        private static int ParseRetryAfter(HttpResponseMessage resp)
        {
            string raw = GetHeaderValue(resp, "Retry-After");
            int sec;
            if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out sec) && sec > 0)
                return sec;
            DateTimeOffset retryDate;
            if (!string.IsNullOrEmpty(raw) && DateTimeOffset.TryParse(raw, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out retryDate))
            {
                int diff = (int)Math.Ceiling((retryDate - DateTimeOffset.UtcNow).TotalSeconds);
                if (diff > 0) return diff;
            }
            return 1;
        }

        private static string ExtractErrorDetail(string body, string fallback)
        {
            try
            {
                Dictionary<string, object> dict = WireJson.ParseObject(body);
                if (dict != null)
                {
                    string d = GetString(dict, "detail");
                    if (!string.IsNullOrEmpty(d)) return d;
                    string m = GetString(dict, "message");
                    if (!string.IsNullOrEmpty(m)) return m;
                }
            }
            catch { }
            return fallback;
        }

        private static WireStateSnapshot ParseAuthoritativeStatusSnapshot(Dictionary<string, object> dict)
        {
            bool rawAllowed = GetBool(dict, "trading_allowed", true);
            bool paused = GetBool(dict, "shield_paused", false);
            bool effectiveAllowed = paused ? true : rawAllowed;
            int remaining = Math.Max(0, GetInt(dict, "cooldown_remaining_seconds", 0));
            string rawStatus = GetString(dict, "status");

            return new WireStateSnapshot
            {
                TradingAllowed = effectiveAllowed,
                Status = string.IsNullOrEmpty(rawStatus)
                    ? (effectiveAllowed ? "GREEN_CLEAR" : "RED_LOCKOUT")
                    : rawStatus,
                ShockAlert = GetBool(dict, "shock_alert", !rawAllowed),
                CooldownRemainingSeconds = paused ? 0 : remaining,
                DirectionalBias = GetDouble(dict, "directional_bias", 0.0),
                LastHeadline = GetString(dict, "last_headline"),
                MatchedTriggers = GetStringArray(dict, "matched_triggers"),
                LastUpdatedUtc = GetString(dict, "last_updated_utc"),
                LastUpdatedNy = GetString(dict, "last_updated_ny"),
                Timestamp = GetString(dict, "timestamp"),
                Subscriber = GetString(dict, "subscriber"),
                Plan = GetString(dict, "plan"),
                Server = GetString(dict, "server"),
                ApiVersion = GetString(dict, "api_version", "v1"),
                IsHydrated = true,
                ShieldPaused = paused,
                PausedUntil = paused ? GetString(dict, "paused_until") : string.Empty
            };
        }

        private static WireLogsResponse ParseLogsResponse(Dictionary<string, object> dict)
        {
            var resp = new WireLogsResponse
            {
                Timestamp = GetString(dict, "timestamp"),
                TotalLoggedEvents = GetInt(dict, "total_logged_events", 0),
                ReturnedCount = GetInt(dict, "returned_count", 0),
                Server = GetString(dict, "server"),
                Logs = GetStringArray(dict, "logs")
            };

            object rawEvents;
            if (dict != null && dict.TryGetValue("events", out rawEvents))
            {
                var list = rawEvents as List<object>;
                if (list != null)
                {
                    var entries = new List<WireLogEntry>(list.Count);
                    foreach (object item in list)
                    {
                        var ed = item as Dictionary<string, object>;
                        if (ed == null) continue;
                        entries.Add(new WireLogEntry
                        {
                            Id = GetNullableInt(ed, "id"),
                            TimestampUtc = GetString(ed, "timestamp_utc"),
                            TimestampNy = GetString(ed, "timestamp_ny"),
                            Status = GetString(ed, "status", "UNKNOWN"),
                            ShockAlert = GetBool(ed, "shock_alert", false),
                            TriggerFamily = GetString(ed, "trigger_family"),
                            CooldownSeconds = GetInt(ed, "cooldown_seconds", 0),
                            DirectionalBias = GetDouble(ed, "directional_bias", 0.0),
                            Headline = GetString(ed, "headline"),
                            MatchedTriggers = GetStringArray(ed, "matched_triggers"),
                            Source = GetString(ed, "source", "rss"),
                            SourceDomain = GetString(ed, "source_domain"),
                            Raw = GetString(ed, "raw")
                        });
                    }
                    resp.Events = entries.ToArray();
                }
            }
            return resp;
        }

        // Typed Dictionary Accessors
        private static string GetString(Dictionary<string, object> dict, string key, string fallback = "")
        {
            object val;
            if (dict != null && dict.TryGetValue(key, out val) && val != null)
            {
                return Convert.ToString(val, CultureInfo.InvariantCulture) ?? fallback;
            }
            return fallback;
        }

        private static bool GetBool(Dictionary<string, object> dict, string key, bool fallback = false)
        {
            object val;
            if (dict != null && dict.TryGetValue(key, out val) && val != null)
            {
                if (val is bool) return (bool)val;
                bool parsed;
                if (bool.TryParse(Convert.ToString(val, CultureInfo.InvariantCulture), out parsed)) return parsed;
            }
            return fallback;
        }

        private static int? GetNullableInt(Dictionary<string, object> dict, string key)
        {
            object val;
            if (dict != null && dict.TryGetValue(key, out val) && val != null)
            {
                if (val is long) return (int)(long)val;
                if (val is double) return (int)Math.Round((double)val);
                int parsed;
                if (int.TryParse(Convert.ToString(val, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out parsed))
                    return parsed;
            }
            return null;
        }

        private static int GetInt(Dictionary<string, object> dict, string key, int fallback = 0)
        {
            object val;
            if (dict != null && dict.TryGetValue(key, out val) && val != null)
            {
                if (val is long) return (int)(long)val;
                if (val is double) return (int)Math.Round((double)val);
                int parsed;
                if (int.TryParse(Convert.ToString(val, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out parsed))
                    return parsed;
            }
            return fallback;
        }

        private static double GetDouble(Dictionary<string, object> dict, string key, double fallback = 0.0)
        {
            object val;
            if (dict != null && dict.TryGetValue(key, out val) && val != null)
            {
                if (val is double) return (double)val;
                if (val is long) return (double)(long)val;
                double parsed;
                if (double.TryParse(Convert.ToString(val, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out parsed))
                    return parsed;
            }
            return fallback;
        }

        private static string[] GetStringArray(Dictionary<string, object> dict, string key)
        {
            object val;
            if (dict != null && dict.TryGetValue(key, out val))
            {
                var list = val as List<object>;
                if (list != null)
                {
                    var result = new string[list.Count];
                    for (int i = 0; i < list.Count; i++)
                    {
                        result[i] = list[i] == null ? string.Empty : Convert.ToString(list[i], CultureInfo.InvariantCulture);
                    }
                    return result;
                }
            }
            return new string[0];
        }
    }

    // ==========================================================================
    // Minimal RFC 8259 Recursive-Descent JSON Parser (Zero External Dependencies)
    // Safe on .NET Framework 4.8 (NinjaTrader 8) where System.Text.Json is absent.
    // ==========================================================================
    internal sealed class WireJson
    {
        private const int MaxDepth = 64;
        private readonly string _src;
        private int _pos;

        private WireJson(string src)
        {
            _src = src ?? string.Empty;
            _pos = 0;
        }

        public static Dictionary<string, object> ParseObject(string json)
        {
            if (string.IsNullOrWhiteSpace(json)) return null;
            var parser = new WireJson(json);
            return parser.ParseValue(0) as Dictionary<string, object>;
        }

        private void SkipWhitespace()
        {
            while (_pos < _src.Length && char.IsWhiteSpace(_src[_pos])) _pos++;
        }

        private object ParseValue(int depth)
        {
            if (depth > MaxDepth) return null;
            SkipWhitespace();
            if (_pos >= _src.Length) return null;
            char c = _src[_pos];
            if (c == '{') return ParseObjectInternal(depth + 1);
            if (c == '[') return ParseArrayInternal(depth + 1);
            if (c == '"') return ParseStringInternal();
            if (c == 't' && MatchLiteral("true")) return true;
            if (c == 'f' && MatchLiteral("false")) return false;
            if (c == 'n' && MatchLiteral("null")) return null;
            return ParseNumberInternal();
        }

        private Dictionary<string, object> ParseObjectInternal(int depth)
        {
            var dict = new Dictionary<string, object>(StringComparer.Ordinal);
            _pos++; // '{'
            SkipWhitespace();
            if (_pos < _src.Length && _src[_pos] == '}')
            {
                _pos++;
                return dict;
            }
            while (_pos < _src.Length)
            {
                SkipWhitespace();
                string key = ParseStringInternal();
                if (key == null) break;
                SkipWhitespace();
                if (_pos < _src.Length && _src[_pos] == ':') _pos++;
                object value = ParseValue(depth);
                dict[key] = value;
                SkipWhitespace();
                if (_pos < _src.Length && _src[_pos] == ',')
                {
                    _pos++;
                    continue;
                }
                if (_pos < _src.Length && _src[_pos] == '}')
                {
                    _pos++;
                    break;
                }
                break;
            }
            return dict;
        }

        private List<object> ParseArrayInternal(int depth)
        {
            var list = new List<object>();
            _pos++; // '['
            SkipWhitespace();
            if (_pos < _src.Length && _src[_pos] == ']')
            {
                _pos++;
                return list;
            }
            while (_pos < _src.Length)
            {
                int before = _pos;
                list.Add(ParseValue(depth));
                SkipWhitespace();
                if (_pos < _src.Length && _src[_pos] == ',')
                {
                    _pos++;
                    continue;
                }
                if (_pos < _src.Length && _src[_pos] == ']')
                {
                    _pos++;
                    break;
                }
                if (_pos == before) _pos++;
                break;
            }
            return list;
        }

        private string ParseStringInternal()
        {
            if (_pos >= _src.Length || _src[_pos] != '"') return null;
            _pos++; // opening '"'
            var sb = new StringBuilder();
            while (_pos < _src.Length)
            {
                char c = _src[_pos++];
                if (c == '"') return sb.ToString();
                if (c == '\\' && _pos < _src.Length)
                {
                    char esc = _src[_pos++];
                    switch (esc)
                    {
                        case '"': sb.Append('"'); break;
                        case '\\': sb.Append('\\'); break;
                        case '/': sb.Append('/'); break;
                        case 'b': sb.Append('\b'); break;
                        case 'f': sb.Append('\f'); break;
                        case 'n': sb.Append('\n'); break;
                        case 'r': sb.Append('\r'); break;
                        case 't': sb.Append('\t'); break;
                        case 'u':
                            if (_pos + 4 <= _src.Length)
                            {
                                string hex = _src.Substring(_pos, 4);
                                int codePoint;
                                if (int.TryParse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out codePoint))
                                {
                                    sb.Append((char)codePoint);
                                }
                                _pos += 4;
                            }
                            break;
                        default:
                            sb.Append(esc);
                            break;
                    }
                }
                else
                {
                    sb.Append(c);
                }
            }
            return sb.ToString();
        }

        private object ParseNumberInternal()
        {
            int start = _pos;
            bool isFloat = false;
            if (_pos < _src.Length && _src[_pos] == '-') _pos++;
            while (_pos < _src.Length)
            {
                char c = _src[_pos];
                if (c >= '0' && c <= '9') { _pos++; continue; }
                if (c == '.' || c == 'e' || c == 'E' || c == '+' || c == '-')
                {
                    isFloat = true;
                    _pos++;
                    continue;
                }
                break;
            }
            if (_pos == start)
            {
                if (_pos < _src.Length) _pos++;
                return null;
            }
            string slice = _src.Substring(start, _pos - start);
            if (!isFloat)
            {
                long lval;
                if (long.TryParse(slice, NumberStyles.Integer, CultureInfo.InvariantCulture, out lval))
                    return lval;
            }
            double dval;
            if (double.TryParse(slice, NumberStyles.Float, CultureInfo.InvariantCulture, out dval))
                return dval;
            return 0.0;
        }

        private bool MatchLiteral(string literal)
        {
            if (_pos + literal.Length > _src.Length) return false;
            if (string.Compare(_src, _pos, literal, 0, literal.Length, StringComparison.Ordinal) == 0)
            {
                _pos += literal.Length;
                return true;
            }
            return false;
        }
    }
}
