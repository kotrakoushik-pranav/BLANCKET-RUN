/*
 * auth-ui.js — landing page: mobile nav, auth modal (login / register), live stats.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  /* ── Mobile nav toggle ───────────────────────────────────────────── */
  const toggle  = $("navToggle");
  const navList = $("navList");
  if (toggle && navList) {
    toggle.addEventListener("click", () => {
      const open = navList.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", (e) => {
      if (!navList.contains(e.target) && e.target !== toggle) {
        navList.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
      }
    });
  }

  /* ── Live stats ──────────────────────────────────────────────────── */
  async function loadStats() {
    try {
      const s = await Api.stats();
      const n = (v) => Number(v || 0).toLocaleString();

      const ids = {
        hStatDonations: n(s.donations), hStatDelivered: n(s.delivered),
        hStatShelters:  n(s.shelters),  hStatVolunteers: n(s.volunteers),
        iStatDonations: n(s.donations), iStatDelivered: n(s.delivered),
        iStatShelters:  n(s.shelters),  iStatVolunteers: n(s.volunteers),
      };
      Object.entries(ids).forEach(([id, val]) => {
        const el = $(id);
        if (el) el.textContent = val;
      });
    } catch (err) {
      const box = $("impactStats");
      if (box) {
        const msg = err && err.code === "NETWORK_ERROR"
          ? "Start the local backend to see live numbers:  cd backend  &&  python local_server.py"
          : (err && err.message) || "Could not load statistics.";
        box.innerHTML = '<p class="alert info" style="grid-column:1/-1">' + msg + "</p>";
      }
    }
  }
  loadStats();

  /* ── Auth modal ──────────────────────────────────────────────────── */
  const modal    = $("authModal");
  const form     = $("authForm");
  const alertBox = $("authAlert");
  let mode       = "login";

  function setMode(m) {
    mode = m;
    const isReg = (m === "register");
    $("authTitle").textContent    = isReg ? "Create account" : "Log in";
    $("authSubtitle").textContent = isReg
      ? "Join Blanket Run to donate, request or deliver supplies."
      : "Welcome back to Blanket Run.";
    $("authSubmit").textContent   = isReg ? "Create account" : "Log in";
    $("authSwitch").textContent   = isReg ? "Log in instead" : "Create account instead";
    $("password").autocomplete    = isReg ? "new-password" : "current-password";
    form.querySelectorAll("[data-reg]").forEach(function (el) { el.hidden = !isReg; });
    updateShelterFields();
    clearErrors();
    alertBox.innerHTML = "";
  }

  function updateShelterFields() {
    const show = mode === "register" && $("role") && $("role").value === "shelter";
    form.querySelectorAll("[data-shelter]").forEach(function (el) { el.hidden = !show; });
  }

  function openModal(m) {
    setMode(m);
    modal.hidden = false;
    var first = form.querySelector("input:not([type=hidden])");
    setTimeout(function () { if (first) first.focus(); }, 60);
  }

  function closeModal() {
    modal.hidden = true;
  }

  document.querySelectorAll("[data-auth]").forEach(function (btn) {
    btn.addEventListener("click", function () { openModal(btn.dataset.auth); });
  });

  if ($("authClose"))  $("authClose").addEventListener("click", closeModal);
  if ($("authSwitch")) $("authSwitch").addEventListener("click", function () {
    setMode(mode === "login" ? "register" : "login");
  });
  if ($("role")) $("role").addEventListener("change", updateShelterFields);

  if (modal) {
    modal.addEventListener("click", function (e) { if (e.target === modal) closeModal(); });
  }
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && modal && !modal.hidden) closeModal();
  });

  if (location.hash === "#login") openModal("login");

  /* ── Validation ──────────────────────────────────────────────────── */
  function clearErrors() {
    form.querySelectorAll("input, select").forEach(function (el) {
      el.removeAttribute("aria-invalid");
    });
    form.querySelectorAll(".err").forEach(function (el) { el.textContent = ""; });
  }

  function markError(inputId, errId, msg) {
    var inp = $(inputId);
    var err = $(errId);
    if (inp) inp.setAttribute("aria-invalid", "true");
    if (err) err.textContent = msg;
  }

  function validate() {
    clearErrors();
    var ok = true;

    function fail(iid, eid, msg) { markError(iid, eid, msg); ok = false; }

    if (mode === "register") {
      if ($("fullName").value.trim().length < 2)
        fail("fullName", "errFullName", "Enter your full name (at least 2 characters).");
      if ($("role").value === "shelter") {
        if ($("shelterName").value.trim().length < 2)
          fail("shelterName", "errShelterName", "Enter the shelter name.");
        if ($("shelterLocation").value.trim().length < 5)
          fail("shelterLocation", "errShelterLocation", "Enter the shelter address (at least 5 characters).");
      }
    }

    if (!/^\S+@\S+\.\S+$/.test($("email").value.trim()))
      fail("email", "errEmail", "Enter a valid email address.");
    if ($("password").value.length < 8)
      fail("password", "errPassword", "Password must be at least 8 characters.");

    return ok;
  }

  /* ── Submit ──────────────────────────────────────────────────────── */
  if (form) form.addEventListener("submit", async function (e) {
    e.preventDefault();
    if (!validate()) return;

    var btn   = $("authSubmit");
    var email = $("email").value.trim();
    var pwd   = $("password").value;

    btn.disabled    = true;
    btn.textContent = mode === "login" ? "Logging in…" : "Creating account…";
    alertBox.innerHTML = "";

    try {
      if (mode === "register") {
        var role    = $("role").value;
        var payload = { email: email, password: pwd, fullName: $("fullName").value.trim(), role: role };
        if (role === "shelter") {
          payload.shelterName = $("shelterName").value.trim();
          payload.location    = $("shelterLocation").value.trim();
          payload.phone       = $("shelterPhone").value.trim();
        }
        await Api.register(payload);
        setMode("login");
        alertBox.innerHTML = '<p class="alert success">Account created! You can now log in.</p>';
        return;
      }

      /* Login */
      var user = await Api.login(email, pwd);
      closeModal();
      location.href = user.role + ".html";

    } catch (err) {
      var msg = (err && err.message) || "Something went wrong. Please try again.";
      alertBox.innerHTML = '<p class="alert error"></p>';
      alertBox.firstChild.textContent = msg;
    } finally {
      btn.disabled    = false;
      btn.textContent = mode === "login" ? "Log in" : "Create account";
    }
  });

})();
