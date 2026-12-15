/**
 * WIRE — Macro Sentiment Shield & Circuit-Breaker API
 * Production Cloudflare Worker TradingView-to-Broker Webhook Gate
 * ===============================================================
 * Sits between upstream signal generators (TradingView alerts, n8n, Make.com,
 * custom webhook bots) and your downstream broker/trade execution endpoint.
 *
 * On each incoming POST /webhook (or POST /):
 *   1. (Optional) Validates X-Webhook-Secret against env.WEBHOOK_SHARED_SECRET.
 *   2. Queries WIRE `GET /v1/status` using header auth (`Authorization: Bearer`
 *      or `X-API-Key`) with a short in-isolate TTL cache (default 1500ms) so
 *      burst alerts stay within plan REST limits (Standard: 60 RPM, Pro: 180 RPM).
 *   3. Evaluates circuit-breaker lockout and shield pause override:
 *      - RED_LOCKOUT (`trading_allowed === false` AND `shield_paused !== true`):
 *        Blocks the order with HTTP 423 Locked and returns WIRE lockout metadata.
 *      - Shield Paused (`shield_paused === true`):
 *        Cleanly bypasses lockout and forwards to broker with header
 *        `X-WIRE-Shield-Status: PAUSED`.
 *      - GREEN_CLEAR (`trading_allowed === true` AND `shield_paused !== true`):
 *        Forwards to broker with header `X-WIRE-Shield-Status: ACTIVE`.
 *   4. Handles HTTP 401/403 (auth error/revoked -> 4003), HTTP 429 (Retry-After),
 *      and configurable `WIRE_FAIL_MODE` ("open" | "closed").
 *
 * Configure secrets via Wrangler (never hardcode real API keys in wrangler.toml):
 *   wrangler secret put WIRE_API_KEY               # e.g. wire_live_YOUR_API_KEY
 *   wrangler secret put DOWNSTREAM_EXECUTION_URL   # Target broker/bot webhook URL
 *   wrangler secret put WEBHOOK_SHARED_SECRET      # Optional X-Webhook-Secret guard
 *
 * Non-secret vars in wrangler.toml:
 *   WIRE_BASE_URL     = "https://wire.sovereigngrid.app"
 *   WIRE_FAIL_MODE    = "open"    # "open" (default) or "closed"
 *   WIRE_CACHE_TTL_MS = "1500"    # "0" disables in-isolate caching
 *   WIRE_AUTH_MODE    = "bearer"  # "bearer" (default) or "x-api-key"
 */

export const SDK_VERSION = "3.2.0";
export const DEFAULT_WIRE_BASE_URL = "https://wire.sovereigngrid.app";

let cachedStatus = null;
let cachedAtMs = 0;

export function resetStatusCache() {
  cachedStatus = null;
  cachedAtMs = 0;
}

function jsonResponse(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...extraHeaders,
    },
  });
}

function buildWireAuthHeaders(env, apiKey) {
  const mode = (env.WIRE_AUTH_MODE || "bearer").trim().toLowerCase();
  const auth = mode === "x-api-key" ? { "X-API-Key": apiKey } : { Authorization: `Bearer ${apiKey}` };
  return {
    ...auth,
    Accept: "application/json",
  };
}

async function fetchWireStatus(env) {
  const apiKey = (env.WIRE_API_KEY || "").trim();
  if (!apiKey) {
    return {
      ok: false,
      code: 500,
      error: "WIRE_API_KEY secret is not configured in Worker environment.",
    };
  }

  const parsedTtl = Number.parseInt(String(env.WIRE_CACHE_TTL_MS ?? "1500"), 10);
  const ttlMs = Number.isNaN(parsedTtl) ? 1500 : Math.max(0, parsedTtl);
  const now = Date.now();
  if (cachedStatus && ttlMs > 0 && now - cachedAtMs < ttlMs) {
    return { ok: true, cached: true, data: cachedStatus };
  }

  const baseUrl = (env.WIRE_BASE_URL || DEFAULT_WIRE_BASE_URL).trim().replace(/\/+$/, "");

  try {
    const resp = await fetch(`${baseUrl}/v1/status`, {
      method: "GET",
      headers: buildWireAuthHeaders(env, apiKey),
    });

    if (resp.status === 200) {
      const data = await resp.json();
      if (ttlMs > 0) {
        cachedStatus = data;
        cachedAtMs = now;
      }
      return { ok: true, cached: false, data };
    }

    if (resp.status === 401 || resp.status === 403) {
      cachedStatus = null;
      return {
        ok: false,
        code: resp.status === 403 ? 4003 : 401,
        authFatal: true,
        error:
          resp.status === 403
            ? "WIRE API key revoked or expired (code 4003)."
            : "WIRE API key rejected (HTTP 401).",
      };
    }

    if (resp.status === 429) {
      const retryAfter = Math.max(
        1,
        Number.parseInt(resp.headers.get("retry-after") || "1", 10) || 1
      );
      return {
        ok: false,
        code: 429,
        retryAfter,
        error: `WIRE rate limit exceeded (Retry-After: ${retryAfter}s).`,
      };
    }

    return {
      ok: false,
      code: resp.status,
      error: `WIRE upstream returned HTTP ${resp.status}.`,
    };
  } catch (err) {
    return {
      ok: false,
      code: 502,
      error: `WIRE upstream unreachable: ${err.message}`,
    };
  }
}

export function evaluateWireGate(check, failMode) {
  if (check.ok) {
    const data = check.data || {};
    const rawTradingAllowed = Boolean(data.trading_allowed);
    const shieldPaused = Boolean(data.shield_paused);
    const pausedUntil = data.paused_until ? String(data.paused_until) : null;
    const allowForward = rawTradingAllowed || shieldPaused;
    const shieldStatusHeader = shieldPaused ? "PAUSED" : "ACTIVE";
    const wireStatus = String(data.status || (rawTradingAllowed ? "GREEN_CLEAR" : "RED_LOCKOUT"));

    return {
      allowForward,
      shieldStatusHeader,
      wireStatus,
      pausedUntil,
      retryAfter: 0,
      gateMeta: {
        status: wireStatus,
        raw_trading_allowed: rawTradingAllowed,
        shield_paused: shieldPaused,
        paused_until: pausedUntil,
        shield_status: shieldStatusHeader,
        bypassed_via_pause: shieldPaused && !rawTradingAllowed,
        shock_alert: Boolean(data.shock_alert),
        cooldown_remaining_seconds: Number(data.cooldown_remaining_seconds || 0),
        directional_bias: Number(data.directional_bias || 0),
        last_headline: String(data.last_headline || ""),
        matched_triggers: Array.isArray(data.matched_triggers) ? data.matched_triggers : [],
      },
    };
  }

  const allowForward = failMode === "open";
  const statusTag = allowForward ? "FAIL_OPEN_BYPASS" : "FAIL_CLOSED_BLOCK";
  return {
    allowForward,
    shieldStatusHeader: statusTag,
    wireStatus: statusTag,
    pausedUntil: null,
    retryAfter: check.retryAfter || 0,
    gateMeta: {
      status: statusTag,
      shield_paused: false,
      paused_until: null,
      shield_status: statusTag,
      bypassed_via_pause: false,
      wire_error_code: check.code,
      retry_after: check.retryAfter || undefined,
      detail: check.error,
    },
  };
}

export default {
  async fetch(request, env = {}) {
    const url = new URL(request.url);
    const failMode =
      (env.WIRE_FAIL_MODE || "open").trim().toLowerCase() === "closed" ? "closed" : "open";

    // Read-only sanitized status probe for monitoring the relay
    if (request.method === "GET" && (url.pathname === "/status" || url.pathname === "/health")) {
      const check = await fetchWireStatus(env);
      if (!check.ok) {
        return jsonResponse(
          {
            relay_status: "degraded",
            fail_mode: failMode,
            trading_allowed: failMode === "open",
            shield_paused: false,
            paused_until: null,
            wire_error_code: check.code,
            retry_after: check.retryAfter || undefined,
            detail: check.error,
          },
          check.code === 429 ? 429 : 503,
          check.retryAfter ? { "Retry-After": String(check.retryAfter) } : {}
        );
      }

      const shieldPaused = Boolean(check.data.shield_paused);
      const pausedUntil = check.data.paused_until ? String(check.data.paused_until) : null;
      const rawAllowed = Boolean(check.data.trading_allowed);

      return jsonResponse({
        relay_status: "online",
        cached: check.cached,
        trading_allowed: rawAllowed || shieldPaused,
        raw_trading_allowed: rawAllowed,
        status: check.data.status,
        shield_paused: shieldPaused,
        paused_until: pausedUntil,
        shield_status: shieldPaused ? "PAUSED" : "ACTIVE",
        cooldown_remaining_seconds: check.data.cooldown_remaining_seconds,
        directional_bias: check.data.directional_bias,
        last_updated_utc: check.data.last_updated_utc,
      });
    }

    // Trade-signal webhook gate: POST /webhook or POST /
    if (request.method === "POST" && (url.pathname === "/webhook" || url.pathname === "/")) {
      const expectedSecret = (env.WEBHOOK_SHARED_SECRET || "").trim();
      if (expectedSecret) {
        const provided = (request.headers.get("x-webhook-secret") || "").trim();
        if (provided !== expectedSecret) {
          return jsonResponse({ action: "rejected", reason: "invalid_webhook_secret" }, 401);
        }
      }

      const rawBody = await request.text();
      const check = await fetchWireStatus(env);
      const decision = evaluateWireGate(check, failMode);

      if (!decision.allowForward) {
        const headers = {
          "X-WIRE-Status": decision.wireStatus,
          "X-WIRE-Shield-Status": decision.shieldStatusHeader,
        };
        if (decision.retryAfter > 0) {
          headers["Retry-After"] = String(decision.retryAfter);
        }
        return jsonResponse(
          {
            action: "blocked_by_wire",
            trading_allowed: false,
            shield_paused: false,
            gate: decision.gateMeta,
          },
          423,
          headers
        );
      }

      const downstream = (env.DOWNSTREAM_EXECUTION_URL || "").trim();
      if (!downstream) {
        return jsonResponse(
          {
            action: "allowed_dry_run",
            trading_allowed: true,
            shield_paused: Boolean(decision.gateMeta.shield_paused),
            gate: decision.gateMeta,
            note: "Set DOWNSTREAM_EXECUTION_URL to forward allowed webhooks.",
          },
          200,
          {
            "X-WIRE-Status": decision.wireStatus,
            "X-WIRE-Shield-Status": decision.shieldStatusHeader,
          }
        );
      }

      const forwardHeaders = {
        "Content-Type": request.headers.get("content-type") || "application/json",
        "X-WIRE-Status": decision.wireStatus,
        "X-WIRE-Shield-Status": decision.shieldStatusHeader,
        "X-WIRE-Bias": String(decision.gateMeta.directional_bias ?? 0),
      };
      if (decision.pausedUntil) {
        forwardHeaders["X-WIRE-Paused-Until"] = decision.pausedUntil;
      }

      const fwdResp = await fetch(downstream, {
        method: "POST",
        headers: forwardHeaders,
        body: rawBody,
      });

      const fwdText = await fwdResp.text();
      return jsonResponse(
        {
          action: "forwarded",
          trading_allowed: true,
          shield_paused: Boolean(decision.gateMeta.shield_paused),
          gate: decision.gateMeta,
          downstream_status: fwdResp.status,
          downstream_body: fwdText.slice(0, 500),
        },
        fwdResp.ok ? 200 : 502,
        {
          "X-WIRE-Status": decision.wireStatus,
          "X-WIRE-Shield-Status": decision.shieldStatusHeader,
        }
      );
    }

    return jsonResponse(
      { detail: "Not found. Use GET /status or POST /webhook (or POST /)." },
      404
    );
  },
};
