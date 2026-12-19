/*
 * common.js — shared UI helpers used by all three role dashboards.
 *
 * IMPORTANT: UI.guard is a navigation convenience, NOT a security boundary.
 * The backend independently validates every JWT and enforces role + ownership.
 */
(function () {
  "use strict";

  /* ── DOM shorthand ──────────────────────────────────────────────────── */
  const $ = (id) => document.getElementById(id);

  /* ── HTML escaping ──────────────────────────────────────────────────── */
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ESC_MAP[c]);
  }

  /* ── text helpers ───────────────────────────────────────────────────── */
  function label(value) {
    return String(value ?? "—")
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function date(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (isNaN(d.getTime())) return "—";
    return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  }

  function datetime(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (isNaN(d.getTime())) return "—";
    return d.toLocaleString(undefined, {
      year: "numeric", month: "short", day: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  }

  /* ── badge ──────────────────────────────────────────────────────────── */
  function badge(status) {
    return `<span class="badge ${esc(status)}">${esc(label(status))}</span>`;
  }

  /* ── alert banner ───────────────────────────────────────────────────── */
  function showAlert(targetId, type, message) {
    const container = typeof targetId === "string" ? $(targetId) : targetId;
    if (!container) return;
    const p = document.createElement("p");
    p.className = "alert " + (type === "success" ? "success" : "error");
    p.textContent = message;
    container.replaceChildren(p);
    if (type === "success") setTimeout(() => { if (p.parentNode) p.remove(); }, 6000);
    // Scroll the alert into view smoothly
    p.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  /* ── empty state ────────────────────────────────────────────────────── */
  function empty(message) {
    return `<div class="empty"><span class="empty-icon">❄️</span><p>${esc(message)}</p></div>`;
  }

  /* ── spinner ────────────────────────────────────────────────────────── */
  function spinner() {
    return '<div class="spinner-wrap"><div class="spinner" role="status"><span class="sr-only">Loading…</span></div></div>';
  }

  /* ── role guard (navigation convenience) ───────────────────────────── */
  function guard(requiredRole) {
    const user     = window.Api?.session?.user?.();
    const hasToken = Boolean(window.Api?.session?.token?.());
    if (!hasToken || !user || user.role !== requiredRole) {
      window.location.replace("index.html#login");
      return false;
    }
    return true;
  }

  /* ── centralised error display ──────────────────────────────────────── */
  function onApiError(err, targetId = "alerts") {
    const msg = err?.message || "Something went wrong. Please try again.";
    showAlert(targetId, "error", msg);
    if (err?.status === 401) {
      setTimeout(() => window.location.replace("index.html#login"), 1500);
    }
  }

  /* ── active-nav highlight ───────────────────────────────────────────── */
  function highlightNav() {
    const hash = window.location.hash || "#overview";
    document.querySelectorAll(".side a").forEach((a) => {
      a.setAttribute("aria-current", a.getAttribute("href") === hash ? "true" : "false");
    });
  }

  window.addEventListener("hashchange", highlightNav);
  document.addEventListener("DOMContentLoaded", highlightNav);

  /* ── export ─────────────────────────────────────────────────────────── */
  window.UI = { $, esc, label, date, datetime, badge, showAlert, empty, spinner, guard, onApiError };
})();
