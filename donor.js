/*
 * donor.js — Donor dashboard.
 * Sections: Overview (stats), Add Donation, Donation History, Profile.
 * All data comes from the backend. No fake/static values.
 */
(function () {
  "use strict";

  const { $, esc, label, date, badge, showAlert, empty, spinner, guard, onApiError } = window.UI;

  if (!guard("donor")) return;

  /* ── logout ──────────────────────────────────────────────────────────── */
  $("logout").addEventListener("click", () => {
    Api.logout();
    location.replace("index.html");
  });

  /* ── nav: highlight active section on scroll/hash ───────────────────── */
  const sections = Array.from(document.querySelectorAll(".main section[id]"));
  const navLinks  = Array.from(document.querySelectorAll(".side a"));

  function setActiveNav(id) {
    navLinks.forEach((a) => {
      a.setAttribute("aria-current", a.getAttribute("href") === "#" + id ? "true" : "false");
    });
  }

  navLinks.forEach((a) => {
    a.addEventListener("click", () => {
      const id = a.getAttribute("href").slice(1);
      setActiveNav(id);
    });
  });

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((e) => { if (e.isIntersecting) setActiveNav(e.target.id); });
    },
    { rootMargin: "-40% 0px -55% 0px" }
  );
  sections.forEach((s) => observer.observe(s));

  /* ── renderers ───────────────────────────────────────────────────────── */
  function renderStats(list) {
    const count = (s) => list.filter((d) => d.status === s).length;
    const inTransit = list.filter((d) => d.status === "in_transit").length;

    $("statTotal").textContent     = list.length;
    $("statAvailable").textContent = count("available");
    $("statClaimed").textContent   = count("claimed") + inTransit;
    $("statDelivered").textContent  = count("delivered");
  }

  function renderHistory(list) {
    const wrap  = $("historyWrap");
    const state = $("historyState");

    if (!list.length) {
      wrap.hidden  = true;
      state.innerHTML = empty("No donations yet. Add your first one above.");
      return;
    }

    state.innerHTML = "";
    wrap.hidden = false;

    $("historyBody").innerHTML = list.map((d) => {
      const canCancel = d.status === "available";
      const cancelBtn = canCancel
        ? `<button class="btn btn-sm btn-danger" data-cancel="${esc(d.donationId)}" title="Cancel this donation">Cancel</button>`
        : `<span class="text-muted">—</span>`;

      const progressPct = d.quantity > 0 ? Math.round((d.quantityDelivered / d.quantity) * 100) : 0;
      const progressBar = `
        <div class="progress-wrap" title="${esc(d.quantityDelivered)} of ${esc(d.quantity)} delivered">
          <div class="progress-bar" style="width:${progressPct}%"></div>
        </div>`;

      return `<tr>
        <td><strong>${esc(d.itemType)}</strong></td>
        <td>${esc(d.quantity)}</td>
        <td>${esc(label(d.condition))}</td>
        <td class="location-cell" title="${esc(d.pickupLocation)}">${esc(d.pickupLocation)}</td>
        <td>${badge(d.status)}</td>
        <td>${progressBar}<small>${esc(d.quantityDelivered)}/${esc(d.quantity)}</small></td>
        <td>${esc(date(d.createdAt))}</td>
        <td>${cancelBtn}</td>
      </tr>`;
    }).join("");
  }

  function renderProfile(u) {
    $("profileCard").innerHTML = `
      <div class="profile-grid">
        <div class="profile-avatar">${esc((u.fullName || "D").charAt(0).toUpperCase())}</div>
        <div>
          <h3 class="profile-name">${esc(u.fullName)}</h3>
          <p class="profile-role-tag">Donor</p>
        </div>
      </div>
      <div class="profile-details">
        <div class="profile-row"><span class="profile-label">Email</span><span>${esc(u.email)}</span></div>
        <div class="profile-row"><span class="profile-label">Role</span><span>Donor</span></div>
        <div class="profile-row"><span class="profile-label">Member since</span><span>${esc(date(u.createdAt))}</span></div>
      </div>
      <button class="btn btn-outline" id="logoutProfile">Log out</button>`;

    document.getElementById("logoutProfile")?.addEventListener("click", () => {
      Api.logout();
      location.replace("index.html");
    });
  }

  /* ── data loading ────────────────────────────────────────────────────── */
  async function loadAll() {
    $("historyState").innerHTML = spinner();
    $("profileCard").innerHTML  = spinner();

    try {
      const [me, res] = await Promise.all([Api.me(), Api.donations.list()]);
      const list = (res.items || []).slice().sort((a, b) =>
        (b.createdAt || "").localeCompare(a.createdAt || "")
      );

      renderProfile(me);
      renderStats(list);
      renderHistory(list);
    } catch (err) {
      $("historyState").innerHTML = "";
      $("profileCard").innerHTML  = `<p class="text-muted">Could not load profile.</p>`;
      onApiError(err);
    }
  }

  /* ── donation form ───────────────────────────────────────────────────── */
  function validateForm() {
    let ok = true;

    function fail(id, msg) {
      const el = $(id);
      el.setAttribute("aria-invalid", "true");
      const err = el.parentElement.querySelector(".err");
      if (err) err.textContent = msg;
      ok = false;
    }
    function clear(id) {
      const el = $(id);
      el.removeAttribute("aria-invalid");
      const err = el.parentElement.querySelector(".err");
      if (err) err.textContent = "";
    }

    ["itemType", "quantity", "condition", "pickupLocation"].forEach(clear);

    if (!$("itemType").value)        fail("itemType",      "Choose an item type.");
    const q = Number($("quantity").value);
    if (!Number.isInteger(q) || q < 1 || q > 500)
                                     fail("quantity",      "Enter a whole number from 1 to 500.");
    if (!$("condition").value)       fail("condition",     "Choose a condition.");
    if ($("pickupLocation").value.trim().length < 5)
                                     fail("pickupLocation","Enter a full pickup address (at least 5 characters).");

    return ok;
  }

  $("donationForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!validateForm()) return;

    const btn = $("donationSubmit");
    btn.disabled    = true;
    btn.textContent = "Adding…";

    try {
      await Api.donations.create({
        itemType:       $("itemType").value,
        quantity:       Number($("quantity").value),
        condition:      $("condition").value,
        pickupLocation: $("pickupLocation").value.trim(),
        description:    $("description").value.trim(),
      });

      e.target.reset();
      showAlert("alerts", "success", "Donation added! Shelters and volunteers can now see it.");
      await loadAll();

      // Scroll to history so the user sees their new donation
      document.getElementById("history")?.scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      onApiError(err);
    } finally {
      btn.disabled    = false;
      btn.textContent = "Add donation";
    }
  });

  /* ── cancel button in history table ─────────────────────────────────── */
  $("historyBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-cancel]");
    if (!btn) return;

    const id = btn.dataset.cancel;
    btn.disabled    = true;
    btn.textContent = "Cancelling…";

    try {
      await Api.donations.setStatus(id, "cancelled");
      showAlert("alerts", "success", "Donation cancelled.");
      await loadAll();
    } catch (err) {
      onApiError(err);
      btn.disabled    = false;
      btn.textContent = "Cancel";
    }
  });

  /* ── boot ────────────────────────────────────────────────────────────── */
  loadAll();
})();
