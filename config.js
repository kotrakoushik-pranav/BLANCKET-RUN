/*
 * config.js — runtime API configuration for Blanket Run.
 *
 * HOW IT WORKS
 * ─────────────────────────────────────────────────────────────────────
 * Production (Vercel):
 *   Frontend and API are on the same domain.
 *   API_BASE = "/api"  (relative — no hardcoded hostname needed).
 *   The browser resolves /api/auth/login against whatever domain it
 *   is currently on, so the same build works on every Vercel preview
 *   URL and the final custom domain without any changes.
 *
 * Local development:
 *   Set LOCAL_MODE = true to override API_BASE with localhost:5000
 *   (the Flask + SQLite dev server in backend/local_server.py).
 *   Set LOCAL_MODE = false when testing against the Vercel preview URL.
 *
 * NEVER put real credentials, secrets or AWS keys in this file.
 * This file is served publicly to every browser.
 * ─────────────────────────────────────────────────────────────────────
 */
(function () {
  var LOCAL_MODE = false; // ← set to true only for local SQLite dev server

  var LOCAL_API  = "http://localhost:5000";
  var PROD_API   = "/api";

  window.BLANKET_CONFIG = {
    API_BASE:   LOCAL_MODE ? LOCAL_API : PROD_API,
    LOCAL_MODE: LOCAL_MODE,
  };
})();
