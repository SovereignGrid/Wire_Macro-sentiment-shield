#!/usr/bin/env node
/**
 * WIRE — Macro Sentiment Shield & Circuit-Breaker API
 * Production Zero-Dependency Node 18+/22+ SSE Client & Webhook Relay
 * ==================================================================
 * Uses native Node 18+/22+ `fetch` + Web Streams (`ReadableStream`) for:
 *   - SSE  : GET /v1/stream (default: https://wire.sovereigngrid.app/v1/stream)
 *            Immediate connection_established + state_snapshot, 15s keepalive heartbeats
 *   - REST : GET /v1/status & GET /v1/logs (including getLockouts() with v3.1.0 fallback)
 *
 * Production Guarantees:
 *   - Strict header auth (Authorization: Bearer wire_live_YOUR_API_KEY or X-API-Key)
 *   - Immediate state_snapshot hydration (GREEN_CLEAR / RED_LOCKOUT + shield_paused)
 *   - shield_paused & paused_until surfacing on state, callbacks, and forwarded webhooks
 *   - cooldown_cleared instant lockout reset
 *   - auth_revoked / 4003 / 4001 / 401 / 403 immediate stop (no reconnect spam)
 *   - 4009 shared WS+SSE concurrency cap (HTTP 429 + X-WIRE-Error-Code: 4009)
 *   - HTTP 429 Retry-After backoff
 *   - Exponential backoff + jitter reconnect + heartbeat idle watchdog
 *   - Optional outbound webhook forwarding via WIRE_WEBHOOK_URL
 */

import { pathToFileURL } from "node:url";

export const SDK_VERSION = "3.2.0";
export const DEFAULT_BASE_URL = "https://wire.sovereigngrid.app";
export const DEFAULT_STREAM_URL = "https://wire.sovereigngrid.app/v1/stream";

export class WireApiError extends Error {
  constructor(message, { code = 0, retryAfter = 0, isConnectionLimit = false } = {}) {
    super(message);
    this.name = "WireApiError";
    this.code = code;
    this.retryAfter = retryAfter;
    this.isConnectionLimit = isConnectionLimit;
  }
}

function normalizeBaseUrl(rawUrl) {
  let cleaned = (rawUrl || DEFAULT_BASE_URL).trim().replace(/\/+$/, "");
  if (cleaned.startsWith("wss://")) cleaned = "https://" + cleaned.slice(6);
  if (cleaned.startsWith("ws://")) cleaned = "http://" + cleaned.slice(5);
  if (cleaned.endsWith("/v1/stream")) cleaned = cleaned.slice(0, -"/v1/stream".length);
  return cleaned || DEFAULT_BASE_URL;
}

function computeBackoffMs(attempt, baseMs = 1000, maxMs = 30000) {
  const exp = Math.min(maxMs, baseMs * Math.pow(2, Math.max(0, attempt - 1)));
  const jitter = exp * 0.25 * Math.random();
  return Math.round(Math.min(maxMs, exp + jitter));
}

function sleep(ms, signal) {
  return new Promise((resolve) => {
    if (signal?.aborted) return resolve();
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      resolve();
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

async function parseHttpError(resp) {
  const status = resp.status;
  let detail = "";
  try {
    const text = await resp.text();
    try {
      const parsed = JSON.parse(text);
      detail = String(parsed.detail || parsed.message || "");
    } catch {
      detail = text.slice(0, 200);
    }
  } catch {
    detail = "";
  }

  if (status === 401) {
    return new WireApiError(detail || "Unauthorized: Invalid or missing API key.", { code: 401 });
  }
  if (status === 403) {
    return new WireApiError(detail || "Forbidden: API key revoked or expired.", { code: 4003 });
  }
  if (status === 429) {
    const wireErrCode = (resp.headers.get("x-wire-error-code") || "").trim();
    if (wireErrCode === "4009") {
      return new WireApiError(
        detail || "Concurrent connection limit exceeded (code 4009).",
        { code: 4009, isConnectionLimit: true }
      );
    }
    const retryAfterRaw = resp.headers.get("retry-after") || "1";
    const retryAfter = Math.max(1, Number.parseInt(retryAfterRaw, 10) || 1);
    return new WireApiError(
      detail || `Rate limit exceeded (Retry-After: ${retryAfter}s).`,
      { code: 429, retryAfter }
    );
  }
  return new WireApiError(detail || `WIRE HTTP error ${status}`, { code: status });
}

export class WireSseClient {
  constructor({
    apiKey,
    baseUrl = DEFAULT_BASE_URL,
    streamUrl = "",
    authHeaderMode = "bearer",
    failMode = "open",
    reconnectBaseMs = 1000,
    reconnectMaxMs = 30000,
    heartbeatTimeoutMs = 45000,
    restTimeoutMs = 10000,
    stopOnConnectionLimit = true,
    webhookUrl = "",
    webhookAllEvents = false,
    onConnected = null,
    onDisconnected = null,
    onStateChanged = null,
    onMacroEvent = null,
    onShockAlert = null,
    onCooldownCleared = null,
    onShieldPauseChanged = null,
    onHeartbeat = null,
    onAuthError = null,
    onConnectionLimit = null,
  } = {}) {
    if (!apiKey || !String(apiKey).trim()) {
      throw new Error("WireSseClient requires a non-empty apiKey.");
    }
    this._apiKey = String(apiKey).trim();
    this.baseUrl = normalizeBaseUrl(streamUrl || baseUrl);
    this.streamUrl = (streamUrl || "").trim()
      ? (streamUrl || "").trim().replace(/\/+$/, "")
      : `${this.baseUrl}/v1/stream`;
    this.authHeaderMode = authHeaderMode;
    this.failMode = failMode === "closed" ? "closed" : "open";
    this.reconnectBaseMs = Math.max(200, reconnectBaseMs);
    this.reconnectMaxMs = Math.max(this.reconnectBaseMs, reconnectMaxMs);
    this.heartbeatTimeoutMs = Math.max(5000, heartbeatTimeoutMs);
    this.restTimeoutMs = Math.max(1000, restTimeoutMs);
    this.stopOnConnectionLimit = Boolean(stopOnConnectionLimit);
    this.webhookUrl = (webhookUrl || "").trim();
    this.webhookAllEvents = Boolean(webhookAllEvents);

    this.onConnected = onConnected;
    this.onDisconnected = onDisconnected;
    this.onStateChanged = onStateChanged;
    this.onMacroEvent = onMacroEvent;
    this.onShockAlert = onShockAlert;
    this.onCooldownCleared = onCooldownCleared;
    this.onShieldPauseChanged = onShieldPauseChanged;
    this.onHeartbeat = onHeartbeat;
    this.onAuthError = onAuthError;
    this.onConnectionLimit = onConnectionLimit;

    this._abortController = null;
    this._connected = false;
    this._hydrated = false;
    this._fatalError = null;
    this._state = {
      trading_allowed: this.failMode === "open",
      status: this.failMode === "open" ? "GREEN_CLEAR" : "RED_LOCKOUT",
      shock_alert: false,
      cooldown_remaining_seconds: 0,
      cooldown_expiry_ms: 0,
      directional_bias: 0.0,
      last_headline: "",
      matched_triggers: [],
      last_updated_utc: "",
      last_updated_ny: "",
      shield_paused: false,
      paused_until: null,
    };
  }

  _authHeaders(extra = {}) {
    const base =
      this.authHeaderMode === "x-api-key"
        ? { "X-API-Key": this._apiKey }
        : { Authorization: `Bearer ${this._apiKey}` };
    return { ...base, ...extra };
  }

  _refreshLocalCooldown() {
    if (!this._state.trading_allowed && this._state.cooldown_expiry_ms > 0) {
      const remMs = this._state.cooldown_expiry_ms - Date.now();
      if (remMs <= 0) {
        this._state.trading_allowed = true;
        this._state.status = "GREEN_CLEAR";
        this._state.shock_alert = false;
        this._state.cooldown_remaining_seconds = 0;
        this._state.cooldown_expiry_ms = 0;
        this._state.matched_triggers = [];
        return 0;
      }
      const remSec = Math.ceil(remMs / 1000);
      this._state.cooldown_remaining_seconds = remSec;
      return remSec;
    }
    return 0;
  }

  isShieldPaused() {
    return Boolean(this._state.shield_paused);
  }

  isTradingSafe() {
    const rem = this._refreshLocalCooldown();
    const paused = Boolean(this._state.shield_paused);
    const activeUnpausedLockout =
      !paused &&
      !this._state.trading_allowed &&
      (rem > 0 || (this._state.cooldown_expiry_ms === 0 && this._hydrated));

    // Preserve known active unpaused lockouts even across brief disconnects.
    if (activeUnpausedLockout) {
      return false;
    }

    // Honor failMode ("open" | "closed") when disconnected, unhydrated, or fatal auth/cap error.
    if (this._fatalError || !this._hydrated || !this._connected) {
      return this.failMode === "open";
    }

    // Connected, hydrated, and healthy: shield_paused cleanly bypasses lockout.
    if (paused) {
      return true;
    }

    return Boolean(this._state.trading_allowed);
  }

  getCachedState() {
    const rem = this._refreshLocalCooldown();
    const paused = Boolean(this._state.shield_paused);
    const allowed = this.isTradingSafe();
    const rawAllowed = Boolean(this._state.trading_allowed);
    return {
      trading_allowed: allowed,
      raw_trading_allowed: rawAllowed,
      status: rawAllowed ? "GREEN_CLEAR" : "RED_LOCKOUT",
      shield_status: paused ? "PAUSED" : "ACTIVE",
      shield_paused: paused,
      paused_until: this._state.paused_until,
      shock_alert: Boolean(this._state.shock_alert && (rem > 0 || !rawAllowed)),
      cooldown_remaining_seconds: rem,
      directional_bias: this._state.directional_bias,
      last_headline: this._state.last_headline,
      matched_triggers: [...this._state.matched_triggers],
      last_updated_utc: this._state.last_updated_utc,
      last_updated_ny: this._state.last_updated_ny,
      hydrated: this._hydrated,
      connected: this._connected,
    };
  }

  // --------------------------------------------------------------------------
  // REST Endpoints: GET /v1/status, GET /v1/logs & getLockouts()
  // --------------------------------------------------------------------------
  async getStatus() {
    const resp = await fetch(`${this.baseUrl}/v1/status`, {
      method: "GET",
      headers: this._authHeaders({ Accept: "application/json" }),
      signal: AbortSignal.timeout(this.restTimeoutMs),
    });
    if (!resp.ok) {
      const err = await parseHttpError(resp);
      if (err.code === 401 || err.code === 4003) {
        this._fatalError = err;
        await this._emit(this.onAuthError, err);
      }
      throw err;
    }
    const payload = await resp.json();
    this._applyStateSnapshot(payload);
    return {
      ...payload,
      shield_paused: Boolean(payload.shield_paused),
      paused_until: payload.paused_until ? String(payload.paused_until) : null,
    };
  }

  async getLogs(limitOrOptions = 20) {
    const opts =
      typeof limitOrOptions === "object" && limitOrOptions !== null
        ? limitOrOptions
        : { limit: limitOrOptions };
    const bounded = Math.max(1, Math.min(500, Number(opts.limit) || 20));
    const params = new URLSearchParams({ limit: String(bounded) });
    if (opts.status && String(opts.status).trim()) {
      params.set("status", String(opts.status).trim());
    }
    const resp = await fetch(`${this.baseUrl}/v1/logs?${params.toString()}`, {
      method: "GET",
      headers: this._authHeaders({ Accept: "application/json" }),
      signal: AbortSignal.timeout(this.restTimeoutMs),
    });
    if (!resp.ok) {
      const err = await parseHttpError(resp);
      if (err.code === 401 || err.code === 4003) {
        this._fatalError = err;
        await this._emit(this.onAuthError, err);
      }
      throw err;
    }
    return resp.json();
  }

  /**
   * Fetch recent RED_LOCKOUT events.
   * Sends `?status=RED_LOCKOUT&limit=<limit>` for WIRE v3.2.0+ server-side filtering,
   * with graceful client-side filtering fallback for v3.1.0 servers.
   */
  async getLockouts(limit = 10) {
    const bounded = Math.max(1, Math.min(500, Number(limit) || 10));
    const data = await this.getLogs({ status: "RED_LOCKOUT", limit: bounded });
    const events = Array.isArray(data.events) ? data.events : [];
    const filtered = events.filter(
      (ev) => ev && (ev.status === "RED_LOCKOUT" || ev.shock_alert === true)
    );
    return filtered.slice(0, bounded);
  }

  // --------------------------------------------------------------------------
  // Frame Handling (Shared Across SSE & Unit Tests)
  // --------------------------------------------------------------------------
  async handleFrame(frame, eventHint = null) {
    if (!frame || typeof frame !== "object") return null;
    const evType = String(frame.type || eventHint || "").trim().toLowerCase();

    if (evType === "connection_established") {
      this._connected = true;
      await this._emit(this.onConnected, frame);
      return null;
    }

    if (evType === "state_snapshot") {
      const prevPaused = this._state.shield_paused;
      this._applyStateSnapshot(frame);
      const cached = this.getCachedState();
      if (cached.shield_paused !== prevPaused) {
        await this._emit(this.onShieldPauseChanged, {
          shield_paused: cached.shield_paused,
          paused_until: cached.paused_until,
          state: cached,
        });
      }
      await this._emit(this.onStateChanged, cached);
      return null;
    }

    if (evType === "macro_event") {
      const prevAllowed = this.isTradingSafe();
      const prevPaused = this._state.shield_paused;
      this._hydrated = true;
      this._state.directional_bias = Number(frame.directional_bias || 0);
      if (frame.headline) this._state.last_headline = String(frame.headline);
      this._state.last_updated_utc = String(frame.timestamp || "");
      this._state.last_updated_ny = String(frame.timestamp_ny || "");
      this._updatePauseFields(frame);

      const shock = Boolean(frame.shock_alert);
      const allowed = frame.trading_allowed !== undefined ? Boolean(frame.trading_allowed) : !shock;
      const remSec = Math.max(
        0,
        Number(frame.cooldown_remaining_seconds ?? frame.cooldown_seconds ?? 0) || 0
      );

      if (!allowed || (shock && remSec > 0)) {
        this._state.trading_allowed = false;
        this._state.status = "RED_LOCKOUT";
        this._state.shock_alert = true;
        if (remSec > 0) {
          const newExpiry = Date.now() + remSec * 1000;
          if (newExpiry > this._state.cooldown_expiry_ms) {
            this._state.cooldown_expiry_ms = newExpiry;
          }
          this._state.cooldown_remaining_seconds = remSec;
        }
        if (Array.isArray(frame.matched_triggers)) {
          this._state.matched_triggers = frame.matched_triggers.map(String);
        }
      } else if (Date.now() >= this._state.cooldown_expiry_ms) {
        this._state.trading_allowed = true;
        this._state.status = "GREEN_CLEAR";
        this._state.shock_alert = false;
        this._state.cooldown_remaining_seconds = 0;
        this._state.cooldown_expiry_ms = 0;
        this._state.matched_triggers = [];
      }

      const cached = this.getCachedState();
      await this._emit(this.onMacroEvent, frame);
      if (shock || !allowed) {
        await this._emit(this.onShockAlert, frame);
      }
      if (cached.shield_paused !== prevPaused) {
        await this._emit(this.onShieldPauseChanged, {
          shield_paused: cached.shield_paused,
          paused_until: cached.paused_until,
          state: cached,
        });
      }
      if (this.isTradingSafe() !== prevAllowed || cached.shield_paused !== prevPaused) {
        await this._emit(this.onStateChanged, cached);
      }
      if (this.webhookUrl && (this.webhookAllEvents || shock || !allowed)) {
        await this._forwardWebhook("macro_event", frame);
      }
      return null;
    }

    if (evType === "cooldown_cleared") {
      const prevAllowed = this.isTradingSafe();
      const prevPaused = this._state.shield_paused;
      this._hydrated = true;
      this._state.trading_allowed = true;
      this._state.status = "GREEN_CLEAR";
      this._state.shock_alert = false;
      this._state.cooldown_remaining_seconds = 0;
      this._state.cooldown_expiry_ms = 0;
      this._state.matched_triggers = [];
      if (frame.timestamp) this._state.last_updated_utc = String(frame.timestamp);
      if (frame.timestamp_ny) this._state.last_updated_ny = String(frame.timestamp_ny);
      this._updatePauseFields(frame);

      const cached = this.getCachedState();
      await this._emit(this.onCooldownCleared, frame);
      if (cached.shield_paused !== prevPaused) {
        await this._emit(this.onShieldPauseChanged, {
          shield_paused: cached.shield_paused,
          paused_until: cached.paused_until,
          state: cached,
        });
      }
      if (this.isTradingSafe() !== prevAllowed || cached.shield_paused !== prevPaused) {
        await this._emit(this.onStateChanged, cached);
      }
      if (this.webhookUrl) {
        await this._forwardWebhook("cooldown_cleared", frame);
      }
      return null;
    }

    if (evType === "heartbeat") {
      await this._emit(this.onHeartbeat, frame);
      return null;
    }

    if (evType === "auth_revoked" || evType === "auth_error") {
      const code = Number(frame.code || (evType === "auth_revoked" ? 4003 : 4001));
      const err = new WireApiError(
        String(frame.message || "WIRE authentication rejected/revoked."),
        { code }
      );
      this._connected = false;
      this._fatalError = err;
      await this._emit(this.onAuthError, err);
      return "stop_auth";
    }

    if (evType === "connection_limit_exceeded") {
      const err = new WireApiError(
        String(frame.message || "Concurrent connection limit exceeded (4009)."),
        { code: 4009, isConnectionLimit: true }
      );
      this._connected = false;
      if (this.stopOnConnectionLimit) this._fatalError = err;
      await this._emit(this.onConnectionLimit, err);
      return "stop_cap";
    }

    return null;
  }

  _updatePauseFields(frame) {
    if ("shield_paused" in frame && frame.shield_paused !== undefined) {
      this._state.shield_paused = Boolean(frame.shield_paused);
    }
    if ("paused_until" in frame) {
      this._state.paused_until = frame.paused_until ? String(frame.paused_until) : null;
    }
  }

  _applyStateSnapshot(frame) {
    const allowed = Boolean(frame.trading_allowed ?? true);
    const remSec = Math.max(0, Number(frame.cooldown_remaining_seconds || 0) || 0);
    this._hydrated = true;
    this._state.trading_allowed = allowed;
    this._state.status = String(frame.status || (allowed ? "GREEN_CLEAR" : "RED_LOCKOUT"));
    this._state.shock_alert = Boolean(frame.shock_alert ?? !allowed);
    this._state.cooldown_remaining_seconds = remSec;
    this._state.cooldown_expiry_ms = !allowed && remSec > 0 ? Date.now() + remSec * 1000 : 0;
    this._state.directional_bias = Number(frame.directional_bias || 0);
    this._state.last_headline = String(frame.last_headline || "");
    this._state.matched_triggers = Array.isArray(frame.matched_triggers)
      ? frame.matched_triggers.map(String)
      : [];
    this._state.last_updated_utc = String(frame.last_updated_utc || "");
    this._state.last_updated_ny = String(frame.last_updated_ny || "");
    this._state.shield_paused = Boolean(frame.shield_paused);
    this._state.paused_until = frame.paused_until ? String(frame.paused_until) : null;
  }

  async _forwardWebhook(eventType, payload) {
    const state = this.getCachedState();
    const headers = {
      "Content-Type": "application/json",
      "X-WIRE-Event": eventType,
      "X-WIRE-Status": state.status,
      "X-WIRE-Shield-Status": state.shield_paused ? "PAUSED" : "ACTIVE",
    };
    if (state.paused_until) {
      headers["X-WIRE-Paused-Until"] = state.paused_until;
    }
    try {
      await fetch(this.webhookUrl, {
        method: "POST",
        headers,
        body: JSON.stringify({ event: eventType, state, payload }),
        signal: AbortSignal.timeout(5000),
      });
    } catch (err) {
      console.error(`[WIRE RELAY WARN] Webhook forward failed: ${err.message}`);
    }
  }

  async _emit(cb, arg) {
    if (typeof cb !== "function") return;
    try {
      await cb(arg);
    } catch (err) {
      console.error(`[WIRE SSE WARN] Callback error: ${err.message}`);
    }
  }

  // --------------------------------------------------------------------------
  // SSE Stream Runner (/v1/stream) with Watchdog & Exponential Backoff+Jitter
  // --------------------------------------------------------------------------
  async run() {
    this._abortController = new AbortController();
    const outerSignal = this._abortController.signal;
    let attempt = 0;

    while (!outerSignal.aborted) {
      attempt += 1;
      let shouldStop = false;
      let customDelayMs = 0;
      let wasConnected = false;

      const reqController = new AbortController();
      const onOuterAbort = () => reqController.abort();
      outerSignal.addEventListener("abort", onOuterAbort, { once: true });

      let watchdogTimer = null;
      const resetWatchdog = () => {
        if (watchdogTimer) clearTimeout(watchdogTimer);
        watchdogTimer = setTimeout(() => reqController.abort(), this.heartbeatTimeoutMs);
      };

      try {
        resetWatchdog();
        const resp = await fetch(this.streamUrl, {
          method: "GET",
          headers: this._authHeaders({
            Accept: "text/event-stream",
            "Cache-Control": "no-cache",
          }),
          signal: reqController.signal,
        });

        if (!resp.ok) {
          const err = await parseHttpError(resp);
          if (err.code === 401 || err.code === 4001 || err.code === 4003) {
            this._fatalError = err;
            await this._emit(this.onAuthError, err);
            shouldStop = true;
          } else if (err.isConnectionLimit) {
            if (this.stopOnConnectionLimit) {
              this._fatalError = err;
              shouldStop = true;
            }
            await this._emit(this.onConnectionLimit, err);
          } else if (err.code === 429 && err.retryAfter > 0) {
            customDelayMs = err.retryAfter * 1000;
          }
        } else if (resp.body) {
          attempt = 0;
          wasConnected = true;
          const reader = resp.body.getReader();
          const decoder = new TextDecoder("utf-8");
          let buffer = "";
          let eventName = null;
          let dataLines = [];

          try {
            while (!outerSignal.aborted) {
              const { value, done } = await reader.read();
              if (done) break;
              resetWatchdog();

              buffer += decoder.decode(value, { stream: true });
              let newlineIdx;
              while ((newlineIdx = buffer.indexOf("\n")) !== -1) {
                const rawLine = buffer.slice(0, newlineIdx);
                buffer = buffer.slice(newlineIdx + 1);
                const line = rawLine.endsWith("\r") ? rawLine.slice(0, -1) : rawLine;

                if (line === "") {
                  if (dataLines.length > 0) {
                    const jsonText = dataLines.join("\n");
                    const evHint = eventName;
                    dataLines = [];
                    eventName = null;
                    try {
                      const frame = JSON.parse(jsonText);
                      const directive = await this.handleFrame(frame, evHint);
                      if (directive === "stop_auth") {
                        shouldStop = true;
                        break;
                      }
                      if (directive === "stop_cap" && this.stopOnConnectionLimit) {
                        shouldStop = true;
                        break;
                      }
                    } catch {
                      // Ignore malformed non-JSON frame
                    }
                  } else {
                    eventName = null;
                  }
                  continue;
                }

                if (line.startsWith(":")) continue;
                if (line.startsWith("event:")) {
                  eventName = line.slice(6).trim();
                } else if (line.startsWith("data:")) {
                  dataLines.push(line.slice(5).trimStart());
                }
              }

              if (shouldStop) break;
            }
          } finally {
            try {
              await reader.cancel();
            } catch {
              // ignore
            }
          }
        }
      } catch {
        if (!outerSignal.aborted) {
          // Transient disconnect or watchdog abort; fall through to backoff reconnect
        }
      } finally {
        if (watchdogTimer) clearTimeout(watchdogTimer);
        outerSignal.removeEventListener("abort", onOuterAbort);
        if (this._connected || wasConnected) {
          this._connected = false;
          await this._emit(this.onDisconnected, this._fatalError);
        }
      }

      if (shouldStop || outerSignal.aborted) break;

      const delayMs =
        customDelayMs > 0
          ? customDelayMs
          : computeBackoffMs(attempt, this.reconnectBaseMs, this.reconnectMaxMs);
      await sleep(delayMs, outerSignal);
    }
  }

  stop() {
    if (this._abortController) {
      this._abortController.abort();
      this._abortController = null;
    }
    this._connected = false;
  }
}

// ----------------------------------------------------------------------------
// CLI Entrypoint:
//   WIRE_API_KEY="wire_live_YOUR_API_KEY" node wire_sse_relay.mjs
// ----------------------------------------------------------------------------
async function cliMain() {
  const args = new Set(process.argv.slice(2));
  const apiKey = (process.env.WIRE_API_KEY || "").trim();
  const baseUrl = (process.env.WIRE_BASE_URL || DEFAULT_BASE_URL).trim();
  const streamUrl = (process.env.WIRE_STREAM_URL || "").trim();
  const webhookUrl = (process.env.WIRE_WEBHOOK_URL || "").trim();
  const webhookAllEvents = (process.env.WIRE_WEBHOOK_ALL_EVENTS || "").trim().toLowerCase() === "true";
  const failMode = (process.env.WIRE_FAIL_MODE || "open").trim().toLowerCase();
  const authHeaderMode = (process.env.WIRE_AUTH_MODE || "bearer").trim().toLowerCase();

  if (!apiKey) {
    console.error(
      "ERROR: Set WIRE_API_KEY (e.g. wire_live_YOUR_API_KEY) before running wire_sse_relay.mjs."
    );
    process.exit(2);
  }

  const smokeMode = args.has("--smoke");
  const client = new WireSseClient({
    apiKey,
    baseUrl,
    streamUrl,
    authHeaderMode,
    failMode,
    webhookUrl,
    webhookAllEvents,
    onConnected: (info) => {
      console.log(
        `[WIRE SSE] Connected (${info.transport}, plan=${info.plan}, sessions=${info.active_connections}/${info.max_connections})`
      );
    },
    onStateChanged: (st) => {
      const pauseTag = st.shield_paused
        ? ` shield_paused=true paused_until=${st.paused_until || "manual"}`
        : " shield_paused=false";
      console.log(
        `[WIRE STATE] status=${st.status} trading_allowed=${st.trading_allowed} cooldown=${st.cooldown_remaining_seconds}s bias=${st.directional_bias}${pauseTag}`
      );
      if (smokeMode) client.stop();
    },
    onShieldPauseChanged: ({ shield_paused, paused_until }) => {
      console.log(
        `[WIRE SHIELD] shield_paused=${shield_paused} paused_until=${paused_until || "none"}`
      );
    },
    onShockAlert: (ev) => {
      const pauseNote = ev.shield_paused ? " [BYPASSED: SHIELD PAUSED]" : "";
      console.log(`[WIRE SHOCK] RED_LOCKOUT ${ev.cooldown_seconds}s${pauseNote} | ${ev.headline}`);
    },
    onCooldownCleared: (cl) => {
      console.log(`[WIRE CLEARED] GREEN_CLEAR (${cl.reason})`);
    },
    onAuthError: (err) => {
      console.error(`[WIRE AUTH ERROR] code=${err.code}: ${err.message}`);
    },
    onConnectionLimit: (err) => {
      console.error(`[WIRE CAP 4009] ${err.message}`);
    },
  });

  if (smokeMode) {
    const status = await client.getStatus();
    console.log(
      `[WIRE REST] /v1/status ok: status=${status.status} shield_paused=${status.shield_paused} server=${status.server}`
    );
  }

  const onSig = () => client.stop();
  process.on("SIGINT", onSig);
  process.on("SIGTERM", onSig);

  await client.run();
  process.exit(client._fatalError ? 1 : 0);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  cliMain().catch((err) => {
    console.error(`[WIRE RELAY FATAL] ${err.message}`);
    process.exit(1);
  });
}
