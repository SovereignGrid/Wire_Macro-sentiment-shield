/**
 * WIRE — Macro Sentiment Shield & Circuit-Breaker API
 * Production Zero-Dependency Node 20+/22+ ESM AWS Lambda Webhook Gate
 * ===================================================================
 * Drop-in serverless trade gate for AWS Lambda Function URLs, API Gateway
 * HTTP API (v2.0), and API Gateway REST API (v1.0).
 *
 * On each incoming POST /webhook (or POST /):
 *   1. (Optional) Validates X-Webhook-Secret against env.WEBHOOK_SHARED_SECRET.
 *   2. Queries WIRE `GET /v1/status` using header auth (`Authorization: Bearer`
 *      or `X-API-Key`) with a short warm-container TTL cache (default 1500ms).
 *   3. Evaluates circuit-breaker lockout and shield pause override:
 *      - RED_LOCKOUT (`trading_allowed === false` AND `shield_paused !== true`):
 *        Returns HTTP 423 Locked with WIRE macro lockout metadata.
 *      - Shield Paused (`shield_paused === true`):
 *        Cleanly bypasses lockout and forwards to broker with header
 *        `X-WIRE-Shield-Status: PAUSED`.
 *      - GREEN_CLEAR (`trading_allowed === true` AND `shield_paused !== true`):
 *        Forwards to broker with header `X-WIRE-Shield-Status: ACTIVE`.
 *   4. Handles HTTP 401/403 (4003 revoked/expired), HTTP 429 (Retry-After),
 *      and configurable `WIRE_FAIL_MODE` ("open" | "closed").
 *
 * Environment Variables (configure in Lambda / Secrets Manager — never hardcode):
 *   WIRE_API_KEY             : Subscriber key (e.g. wire_live_YOUR_API_KEY)
 *   WIRE_BASE_URL            : https://wire.sovereigngrid.app (default)
 *   WIRE_FAIL_MODE           : "open" (default) or "closed"
 *   WIRE_CACHE_TTL_MS        : "1500" (default; "0" disables warm cache)
 *   WIRE_TIMEOUT_MS          : "5000" (default upstream fetch timeout)
 *   WIRE_AUTH_MODE           : "bearer" (default) or "x-api-key"
 *   DOWNSTREAM_EXECUTION_URL : Target broker/bot webhook URL
 *   WEBHOOK_SHARED_SECRET    : Optional X-Webhook-Secret header guard
 */

export const SDK_VERSION = "3.2.0";
export const DEFAULT_WIRE_BASE_URL = "https://wire.sovereigngrid.app";

let cachedStatus = null;
let cachedAtMs = 0;

export function resetStatusCache() {
  cachedStatus = null;
  cachedAtMs = 0;
}

function lambdaJsonResponse(body, statusCode = 200, extraHeaders = {}) {
  return {
    statusCode,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...extraHeaders,
    },
    body: JSON.stringify(body),
  };
}

function normalizeHeaders(rawHeaders) {
  const out = {};
  if (!rawHeaders || typeof rawHeaders !== "object") return out;
  for (const [k, v] of Object.entries(rawHeaders)) {
    if (v !== undefined && v !== null) {
      out[k.toLowerCase()] = String(v);
    }
  }
  return out;
}

function extractRequestParts(event) {
  const method = String(
    event?.requestContext?.http?.method || event?.httpMethod || "POST"
  ).toUpperCase();
  const rawPath = String(
    event?.rawPath || event?.path || event?.requestContext?.http?.path || "/webhook"
  );
  const path = rawPath.replace(/\/+$/, "") || "/";
  const headers = normalizeHeaders(event?.headers);

  let body = "";
  if (typeof event?.body === "string") {
    body = event.isBase64Encoded
      ? Buffer.from(event.body, "base64").toString("utf-8")
      : event.body;
  } else if (event?.body && typeof event.body === "object") {
    body = JSON.stringify(event.body);
  }

  return { method, path, headers, body };
}

function buildWireAuthHeaders(env, apiKey) {
  const mode = (env.WIRE_AUTH_MODE || "bearer").trim().toLowerCase();
  const auth =
    mode === "x-api-key" ? { "X-API-Key": apiKey } : { Authorization: `Bearer ${apiKey}` };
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
      error: "WIRE_API_KEY environment variable is not configured.",
    };
  }

  const parsedTtl = Number.parseInt(String(env.WIRE_CACHE_TTL_MS ?? "1500"), 10);
  const ttlMs = Number.isNaN(parsedTtl) ? 1500 : Math.max(0, parsedTtl);
  const now = Date.now();
  if (cachedStatus && ttlMs > 0 && now - cachedAtMs < ttlMs) {
    return { ok: true, cached: true, data: cachedStatus };
  }

  const parsedTimeout = Number.parseInt(String(env.WIRE_TIMEOUT_MS ?? "5000"), 10);
  const timeoutMs = Number.isNaN(parsedTimeout) ? 5000 : Math.max(500, parsedTimeout);
  const baseUrl = (env.WIRE_BASE_URL || DEFAULT_WIRE_BASE_URL).trim().replace(/\/+$/, "");

  try {
    const resp = await fetch(`${baseUrl}/v1/status`, {
      method: "GET",
      headers: buildWireAuthHeaders(env, apiKey),
      signal: AbortSignal.timeout(timeoutMs),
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

export function createLambdaGateHandler(envOverride = null) {
  return async function wireLambdaGateHandler(event = {}) {
    const env = envOverride || process.env;
    const failMode =
      (env.WIRE_FAIL_MODE || "open").trim().toLowerCase() === "closed" ? "closed" : "open";
    const { method, path, headers, body } = extractRequestParts(event);

    // Read-only status probe: GET /status or GET /health
    if (method === "GET" && (path === "/status" || path === "/health")) {
      const check = await fetchWireStatus(env);
      if (!check.ok) {
        return lambdaJsonResponse(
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

      return lambdaJsonResponse({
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
    if (method === "POST" && (path === "/webhook" || path === "/")) {
      const expectedSecret = (env.WEBHOOK_SHARED_SECRET || "").trim();
      if (expectedSecret) {
        const provided = (headers["x-webhook-secret"] || "").trim();
        if (provided !== expectedSecret) {
          return lambdaJsonResponse({ action: "rejected", reason: "invalid_webhook_secret" }, 401);
        }
      }

      const check = await fetchWireStatus(env);
      const decision = evaluateWireGate(check, failMode);

      if (!decision.allowForward) {
        const respHeaders = {
          "X-WIRE-Status": decision.wireStatus,
          "X-WIRE-Shield-Status": decision.shieldStatusHeader,
        };
        if (decision.retryAfter > 0) {
          respHeaders["Retry-After"] = String(decision.retryAfter);
        }
        return lambdaJsonResponse(
          {
            action: "blocked_by_wire",
            trading_allowed: false,
            shield_paused: false,
            gate: decision.gateMeta,
          },
          423,
          respHeaders
        );
      }

      const downstream = (env.DOWNSTREAM_EXECUTION_URL || "").trim();
      if (!downstream) {
        return lambdaJsonResponse(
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

      const parsedTimeout = Number.parseInt(String(env.WIRE_TIMEOUT_MS ?? "5000"), 10);
      const timeoutMs = Number.isNaN(parsedTimeout) ? 5000 : Math.max(500, parsedTimeout);
      const forwardHeaders = {
        "Content-Type": headers["content-type"] || "application/json",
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
        body,
        signal: AbortSignal.timeout(timeoutMs),
      });

      const fwdText = await fwdResp.text();
      return lambdaJsonResponse(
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

    return lambdaJsonResponse(
      { detail: "Not found. Use GET /status or POST /webhook (or POST /)." },
      404
    );
  };
}

export const handler = createLambdaGateHandler();
