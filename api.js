/*
 * api.js — the only module that talks to the backend.
 *
 * Works with both environments:
 *   LOCAL:      Flask server on http://localhost:5000  (config.js LOCAL_MODE: true)
 *   PRODUCTION: AWS API Gateway + Cognito             (config.js LOCAL_MODE: false)
 *
 * The token is stored in sessionStorage so it is cleared when the tab closes.
 * The user object (role, name, email) is stored alongside it for quick reads.
 */
(function () {
  "use strict";

  const TOKEN_KEY = "br_token";
  const USER_KEY  = "br_user";

  /* ── configuration ──────────────────────────────────────────────────── */
  function base() {
    const cfg = window.BLANKET_CONFIG || {};
    if (!cfg.API_BASE) throw new ApiError("API_BASE is not set in config.js.", 0);
    return cfg.API_BASE.replace(/\/$/, "");
  }

  /* ── error type ─────────────────────────────────────────────────────── */
  class ApiError extends Error {
    constructor(message, status, code) {
      super(message);
      this.status = status || 0;
      this.code   = code   || "UNKNOWN";
    }
  }

  /* ── session helpers ────────────────────────────────────────────────── */
  const session = {
    token() { return sessionStorage.getItem(TOKEN_KEY); },
    user()  {
      try { return JSON.parse(sessionStorage.getItem(USER_KEY)); }
      catch { return null; }
    },
    save(token, user) {
      sessionStorage.setItem(TOKEN_KEY, token);
      sessionStorage.setItem(USER_KEY, JSON.stringify(user));
    },
    clear() {
      sessionStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(USER_KEY);
    },
  };

  /* ── core fetch wrapper ─────────────────────────────────────────────── */
  async function request(method, path, body, requireAuth = true) {
    const headers = { "Content-Type": "application/json" };

    if (requireAuth) {
      const t = session.token();
      if (!t) {
        session.clear();
        throw new ApiError("Please log in to continue.", 401, "UNAUTHENTICATED");
      }
      headers["Authorization"] = "Bearer " + t;
    }

    let res;
    try {
      res = await fetch(base() + path, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (networkErr) {
      if (networkErr instanceof ApiError) throw networkErr;
      throw new ApiError(
        "Cannot reach the server. Make sure the local backend is running: cd backend && python local_server.py",
        0,
        "NETWORK_ERROR"
      );
    }

    let data = {};
    try { data = await res.json(); } catch { /* empty body or non-JSON */ }

    if (res.status === 401) {
      session.clear();
    }

    if (!res.ok) {
      throw new ApiError(
        data.message || `Request failed (${res.status}).`,
        res.status,
        data.code || "API_ERROR"
      );
    }

    return data;
  }

  /* ── public API surface ─────────────────────────────────────────────── */
  window.Api = {
    ApiError,
    session,

    /* Auth */
    register(payload) {
      return request("POST", "/auth/register", payload, false);
    },
    async login(email, password) {
      const data = await request("POST", "/auth/login", { email, password }, false);
      session.save(data.idToken, data.user);
      return data.user;
    },
    logout() { session.clear(); },
    me()     { return request("GET", "/me"); },

    /* Stats — public */
    stats() { return request("GET", "/stats", undefined, false); },

    /* Donations */
    donations: {
      list()          { return request("GET",   "/donations"); },
      create(payload) { return request("POST",  "/donations", payload); },
      get(id)         { return request("GET",   "/donations/" + encodeURIComponent(id)); },
      setStatus(id, status) {
        return request("PATCH", "/donations/" + encodeURIComponent(id) + "/status", { status });
      },
    },

    /* Shelter requests */
    requests: {
      list()          { return request("GET",   "/requests"); },
      create(payload) { return request("POST",  "/requests", payload); },
      get(id)         { return request("GET",   "/requests/" + encodeURIComponent(id)); },
      setStatus(id, status) {
        return request("PATCH", "/requests/" + encodeURIComponent(id) + "/status", { status });
      },
    },

    /* Volunteer tasks */
    tasks: {
      available()     { return request("GET",  "/tasks/available"); },
      mine()          { return request("GET",  "/tasks/mine"); },
      claim(id)       { return request("POST", "/tasks/" + encodeURIComponent(id) + "/claim"); },
      setStatus(id, status) {
        return request("PATCH", "/tasks/" + encodeURIComponent(id) + "/status", { status });
      },
    },
  };
})();
