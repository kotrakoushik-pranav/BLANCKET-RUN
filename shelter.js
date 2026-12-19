/*
 * shelter.js — Shelter dashboard.
 * Sections: Overview (stats), Request Supplies, Available Donations, My Requests, Profile.
 */
(function () {
  "use strict";

  const { $, esc, label, date, badge, showAlert, empty, spinner, guard, onApiError } = window.UI;

  if (!guard("shelter")) return;

  /* ── logout ──────────────────────────────────────────────────────────── */
  $("logout").addEventListener("click", () => {
    Api.logout();
    location.replace("index.html");
  });

  /* ── nav ─────────────────────────────────────────────────────────────── */
  const navLinks = Array.from(document.querySelectorAll(".side a"));
  const sections = Array.from(document.querySelectorAll(".main section[id]"));

  function setActiveNav(id) {
    navLinks.forEach((a) => {
      a.setAttribute("aria-current", a.getAttribute("href") === "#" + id ? "true" : "false");
    });
  }

  navLinks.forEach((a) => {
    a.addEventListener("click", () => setActiveNav(a.getAttribute("href").slice(1)));
  });

  const observer = new IntersectionObserver(
    (entries) => entries.forEach((e) => { if (e.isIntersecting) setActiveNav(e.target.id); }),
    { rootMargin: "-40% 0px -55% 0px" }
  );
  sections.forEach((s) => observer.observe(s));

  /* ── state ───────────────────────────────────────────────────────────── */
  let currentUser = null;
  let requests    = [];
  let donations   = [];

  /* ── render: stats ──────────────────────────────────────────────────── */
  function renderStats() {
    const active    = requests.filter((r) => !["fulfilled", "cancelled"].includes(r.status));
    const fulfilled = requests.filter((r) => r.status === "fulfilled");
    const totalUnits = donations.reduce((s, d) => s + Number(d.quantity || 0), 0);

    $("statRequests").textContent  = requests.length;
    $("statPending").textContent   = active.length;
    $("statFulfilled").textContent  = fulfilled.length;
    $("statSupplies").textContent  = totalUnits.toLocaleString();
  }

  /* ── render: profile ────────────────────────────────────────────────── */
  function renderProfile(u) {
    const name = u.shelterName || u.fullName || "Shelter";
    $("profileCard").innerHTML = `
      <div class="profile-grid">
        <div class="profile-avatar shelter-avatar">${esc(name.charAt(0).toUpperCase())}</div>
        <div>
          <h3 class="profile-name">${esc(name)}</h3>
          <p class="profile-role-tag shelter-tag">Shelter</p>
        </div>
      </div>
      <div class="profile-details">
        <div class="profile-row"><span class="profile-label">Contact name</span><span>${esc(u.fullName || "—")}</span></div>
        <div class="profile-row"><span class="profile-label">Email</span><span>${esc(u.email || "—")}</span></div>
        <div class="profile-row"><span class="profile-label">Location</span><span>${esc(u.location || "Not provided")}</span></div>
        <div class="profile-row"><span class="profile-label">Phone</span><span>${esc(u.phone || "Not provided")}</span></div>
        <div class="profile-row"><span class="profile-label">Member since</span><span>${esc(date(u.createdAt))}</span></div>
      </div>
      <button class="btn btn-outline" id="logoutProfile">Log out</button>`;

    document.getElementById("logoutProfile")?.addEventListener("click", () => {
      Api.logout();
      location.replace("index.html");
    });

    // Pre-fill location field if empty
    const locField = $("location");
    if (u.location && locField && !locField.value) locField.value = u.location;
  }

  /* ── render: available donations ───────────────────────────────────── */
  function renderDonations() {
    const box = $("availableDonations");
    if (!donations.length) {
      box.innerHTML = empty("No unmatched donations are available right now. When a donor lists items that match your requests, they will appear here and be matched automatically.");
      return;
    }

    box.innerHTML = `
      <div class="tablewrap">
        <table>
          <thead><tr>
            <th>Item type</th><th>Available qty</th><th>Condition</th>
            <th>Pickup area</th><th>Status</th><th>Listed on</th>
          </tr></thead>
          <tbody>
            ${donations.map((d) => `<tr>
              <td><strong>${esc(d.itemType)}</strong></td>
              <td>${esc(d.quantity)}</td>
              <td>${esc(label(d.condition))}</td>
              <td>${esc(d.pickupArea || "Area not disclosed")}</td>
              <td>${badge(d.status)}</td>
              <td>${esc(date(d.createdAt))}</td>
            </tr>`).join("")}
          </tbody>
        </table>
      </div>`;
  }

  /* ── render: requests ───────────────────────────────────────────────── */
  function renderRequests() {
    const active  = requests.filter((r) => !["fulfilled", "cancelled"].includes(r.status));
    const history = requests.filter((r) =>  ["fulfilled", "cancelled"].includes(r.status));

    /* Active requests */
    if (!active.length) {
      $("activeRequests").innerHTML = empty("No active requests. Submit a request above to get started.");
    } else {
      $("activeRequests").innerHTML = `
        <div class="tablewrap">
          <table>
            <thead><tr>
              <th>Item</th><th>Requested</th><th>Still needed</th>
              <th>Urgency</th><th>Status</th><th>Delivery</th><th>Created</th><th>Action</th>
            </tr></thead>
            <tbody>
              ${active.map((r) => {
                const filled = r.quantity - (r.quantityRemaining ?? r.quantity);
                const pct    = r.quantity > 0 ? Math.round((filled / r.quantity) * 100) : 0;
                const bar    = `<div class="progress-wrap" title="${pct}% matched">
                  <div class="progress-bar" style="width:${pct}%"></div></div>`;
                const canCancel = r.status === "pending";
                const action    = canCancel
                  ? `<button class="btn btn-sm btn-danger" data-cancel-request="${esc(r.requestId)}">Cancel</button>`
                  : "—";
                return `<tr>
                  <td><strong>${esc(r.itemType)}</strong></td>
                  <td>${esc(r.quantity)}</td>
                  <td>${esc(r.quantityRemaining ?? r.quantity)}</td>
                  <td>${badge(r.urgency)}</td>
                  <td>${badge(r.status)}</td>
                  <td>${r.deliveryStatus ? badge(r.deliveryStatus) : "—"}</td>
                  <td>${esc(date(r.createdAt))}</td>
                  <td>${action}</td>
                </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>`;
    }

    /* History */
    if (!history.length) {
      $("requestHistory").innerHTML = empty("Fulfilled or cancelled requests will appear here.");
    } else {
      $("requestHistory").innerHTML = `
        <div class="tablewrap">
          <table>
            <thead><tr>
              <th>Item</th><th>Requested</th><th>Delivered</th><th>Status</th><th>Created</th>
            </tr></thead>
            <tbody>
              ${history.map((r) => `<tr>
                <td><strong>${esc(r.itemType)}</strong></td>
                <td>${esc(r.quantity)}</td>
                <td>${esc(r.quantityDelivered || 0)}</td>
                <td>${badge(r.status)}</td>
                <td>${esc(date(r.createdAt))}</td>
              </tr>`).join("")}
            </tbody>
          </table>
        </div>`;
    }
  }

  /* ── data loading ────────────────────────────────────────────────────── */
  async function loadAll() {
    $("activeRequests").innerHTML   = spinner();
    $("availableDonations").innerHTML = spinner();
    $("profileCard").innerHTML       = spinner();

    try {
      const [user, reqResult, donResult] = await Promise.all([
        Api.me(),
        Api.requests.list(),
        Api.donations.list(),
      ]);

      currentUser = user;
      requests  = (reqResult.items || []).slice().sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""));
      donations = (donResult.items || []).slice().sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""));

      renderProfile(currentUser);
      renderStats();
      renderDonations();
      renderRequests();
    } catch (err) {
      onApiError(err);
      $("activeRequests").innerHTML     = empty("Unable to load requests.");
      $("availableDonations").innerHTML = empty("Unable to load available donations.");
      $("profileCard").innerHTML         = `<p class="text-muted">Could not load profile.</p>`;
    }
  }

  /* ── request form validation ─────────────────────────────────────────── */
  function validateRequest() {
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

    ["itemType", "quantity", "location"].forEach(clear);

    if (!$("itemType").value) fail("itemType", "Choose an item type.");
    const q = Number($("quantity").value);
    if (!Number.isInteger(q) || q < 1 || q > 1000)
      fail("quantity", "Enter a whole number from 1 to 1000.");
    if ($("location").value.trim().length < 5)
      fail("location", "Enter the full shelter delivery address (at least 5 characters).");

    return ok;
  }

  $("requestForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!validateRequest()) return;

    const btn = $("requestSubmit");
    btn.disabled    = true;
    btn.textContent = "Submitting…";

    try {
      await Api.requests.create({
        itemType: $("itemType").value,
        quantity: Number($("quantity").value),
        urgency:  $("urgency").value,
        location: $("location").value.trim(),
      });

      e.target.reset();
      if (currentUser?.location) $("location").value = currentUser.location;

      showAlert("alerts", "success", "Request submitted! Blanket Run will match available donations automatically.");
      await loadAll();
      document.getElementById("requests")?.scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      onApiError(err);
    } finally {
      btn.disabled    = false;
      btn.textContent = "Submit request";
    }
  });

  /* ── cancel request ──────────────────────────────────────────────────── */
  $("activeRequests").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-cancel-request]");
    if (!btn) return;

    btn.disabled    = true;
    btn.textContent = "Cancelling…";

    try {
      await Api.requests.setStatus(btn.dataset.cancelRequest, "cancelled");
      showAlert("alerts", "success", "Request cancelled.");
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
