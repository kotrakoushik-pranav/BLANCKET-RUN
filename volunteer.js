/*
 * volunteer.js — Volunteer dashboard.
 * Sections: Overview (stats), Available Tasks, My Deliveries, Profile.
 *
 * Task workflow: available → assigned → picked_up → in_transit → delivered
 * Critical: task claiming enforced server-side. Two volunteers cannot claim the same task.
 */
(function () {
  "use strict";

  const { $, esc, label, date, datetime, badge, showAlert, empty, spinner, guard, onApiError } = window.UI;

  if (!guard("volunteer")) return;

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
  let available = [];
  let mine      = [];

  /* ── render: stats ───────────────────────────────────────────────────── */
  function renderStats() {
    $("statAvailable").textContent = available.length;
    $("statActive").textContent    = mine.filter((t) => t.status !== "delivered").length;
    $("statDelivered").textContent  = mine.filter((t) => t.status === "delivered").length;
  }

  /* ── render: profile ─────────────────────────────────────────────────── */
  function renderProfile(u) {
    $("profileCard").innerHTML = `
      <div class="profile-grid">
        <div class="profile-avatar volunteer-avatar">${esc((u.fullName || "V").charAt(0).toUpperCase())}</div>
        <div>
          <h3 class="profile-name">${esc(u.fullName || "Volunteer")}</h3>
          <p class="profile-role-tag volunteer-tag">Volunteer</p>
        </div>
      </div>
      <div class="profile-details">
        <div class="profile-row"><span class="profile-label">Email</span><span>${esc(u.email || "—")}</span></div>
        <div class="profile-row"><span class="profile-label">Role</span><span>Volunteer</span></div>
        <div class="profile-row"><span class="profile-label">Member since</span><span>${esc(date(u.createdAt))}</span></div>
        <div class="profile-row"><span class="profile-label">Deliveries completed</span>
          <span>${mine.filter((t) => t.status === "delivered").length}</span></div>
      </div>
      <button class="btn btn-outline" id="logoutProfile">Log out</button>`;

    document.getElementById("logoutProfile")?.addEventListener("click", () => {
      Api.logout();
      location.replace("index.html");
    });
  }

  /* ── urgency colour helper ───────────────────────────────────────────── */
  const URGENCY_CLASS = { critical: "urgency-critical", high: "urgency-high", medium: "", low: "urgency-low" };

  /* ── render: available tasks ─────────────────────────────────────────── */
  function renderAvailable() {
    const box = $("availableTasks");
    if (!available.length) {
      box.innerHTML = empty("No unclaimed delivery tasks right now. Check back soon — tasks appear when a donation is matched with a shelter request.");
      return;
    }

    box.innerHTML = `<div class="task-grid">${available.map((t) => `
      <article class="card task-card ${esc(URGENCY_CLASS[t.urgency] || "")}">
        <div class="task-header">
          <span class="task-type">${esc(t.itemType)}</span>
          ${badge(t.urgency)}
        </div>
        <div class="task-qty">${esc(t.quantity)} item${t.quantity !== 1 ? "s" : ""}</div>
        <dl class="task-details">
          <dt>Condition</dt><dd>${esc(label(t.condition))}</dd>
          <dt>Pickup area</dt><dd>${esc(t.pickupLocation || "Shared after claim")}</dd>
          <dt>Destination area</dt><dd>${esc(t.destination || "Shared after claim")}</dd>
          <dt>Shelter</dt><dd>${esc(t.shelterName || "—")}</dd>
        </dl>
        <p class="task-hint">📍 Exact addresses revealed after claiming.</p>
        <button class="btn btn-sm task-claim-btn" data-claim="${esc(t.taskId)}">
          Claim this delivery
        </button>
      </article>`).join("")}</div>`;
  }

  /* ── next-step helper ────────────────────────────────────────────────── */
  function nextStep(task) {
    const steps = {
      assigned:  ["picked_up",  "Mark as Picked Up",   "📦"],
      picked_up: ["in_transit", "Mark as In Transit",  "🚗"],
      in_transit:["delivered",  "Mark as Delivered",   "✅"],
    };
    return steps[task.status] || null;
  }

  /* ── status step labels ──────────────────────────────────────────────── */
  const STATUS_STEPS = ["assigned", "picked_up", "in_transit", "delivered"];

  function statusProgress(status) {
    const idx = STATUS_STEPS.indexOf(status);
    return STATUS_STEPS.map((s, i) => {
      const cls = i < idx ? "step-done" : i === idx ? "step-active" : "step-pending";
      return `<span class="step ${cls}" title="${esc(label(s))}">${esc(label(s))}</span>`;
    }).join('<span class="step-sep">→</span>');
  }

  /* ── render: my tasks ────────────────────────────────────────────────── */
  function renderMine() {
    const box = $("myTasks");
    if (!mine.length) {
      box.innerHTML = empty("You have not claimed any deliveries yet. Tasks you claim will appear here with full address details.");
      return;
    }

    const ordered = mine.slice().sort((a, b) => (b.updatedAt || "").localeCompare(a.updatedAt || ""));

    box.innerHTML = `<div class="task-grid">${ordered.map((t) => {
      const step    = nextStep(t);
      const isDone  = t.status === "delivered";

      return `
        <article class="card task-card my-task ${isDone ? "task-done" : ""}">
          <div class="task-header">
            <span class="task-type">${esc(t.itemType)}</span>
            ${badge(t.status)}
          </div>
          <div class="task-qty">${esc(t.quantity)} item${t.quantity !== 1 ? "s" : ""}</div>

          <div class="status-progress">${statusProgress(t.status)}</div>

          <dl class="task-details">
            <dt>Pickup</dt><dd class="address">${esc(t.pickupLocation)}</dd>
            <dt>Deliver to</dt><dd class="address">${esc(t.destination)}</dd>
            <dt>Shelter</dt><dd>${esc(t.shelterName || "—")}</dd>
            <dt>Condition</dt><dd>${esc(label(t.condition))}</dd>
            ${t.description ? `<dt>Notes</dt><dd class="task-notes">${esc(t.description)}</dd>` : ""}
            <dt>Claimed</dt><dd>${esc(datetime(t.claimedAt))}</dd>
            ${isDone ? `<dt>Delivered</dt><dd>${esc(datetime(t.deliveredAt))}</dd>` : ""}
          </dl>

          ${step
            ? `<button class="btn btn-sm task-status-btn"
                 data-task="${esc(t.taskId)}"
                 data-next="${esc(step[0])}">
                 ${esc(step[2])} ${esc(step[1])}
               </button>`
            : `<p class="delivery-complete">🎉 Delivery complete!</p>`}
        </article>`;
    }).join("")}</div>`;
  }

  /* ── data loading ─────────────────────────────────────────────────────── */
  async function loadAll() {
    $("availableTasks").innerHTML = spinner();
    $("myTasks").innerHTML        = spinner();
    $("profileCard").innerHTML     = spinner();

    try {
      const [user, avail, myOwn] = await Promise.all([
        Api.me(),
        Api.tasks.available(),
        Api.tasks.mine(),
      ]);

      available = avail.items  || [];
      mine      = myOwn.items  || [];

      renderProfile(user);
      renderStats();
      renderAvailable();
      renderMine();
    } catch (err) {
      onApiError(err);
      $("availableTasks").innerHTML = empty("Unable to load available tasks.");
      $("myTasks").innerHTML        = empty("Unable to load your deliveries.");
      $("profileCard").innerHTML     = `<p class="text-muted">Could not load profile.</p>`;
    }
  }

  /* ── claim task ──────────────────────────────────────────────────────── */
  $("availableTasks").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-claim]");
    if (!btn) return;

    btn.disabled    = true;
    btn.textContent = "Claiming…";

    try {
      await Api.tasks.claim(btn.dataset.claim);
      showAlert("alerts", "success", "Task claimed! Full pickup and delivery addresses are now in My Deliveries.");
      await loadAll();
      document.getElementById("my-tasks")?.scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      if (err?.status === 409) {
        showAlert("alerts", "error", "Another volunteer just claimed that task. The list has been refreshed.");
        await loadAll();
      } else {
        onApiError(err);
        btn.disabled    = false;
        btn.textContent = "Claim this delivery";
      }
    }
  });

  /* ── update task status ──────────────────────────────────────────────── */
  $("myTasks").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-task][data-next]");
    if (!btn) return;

    const originalText = btn.textContent;
    btn.disabled    = true;
    btn.textContent = "Updating…";

    try {
      await Api.tasks.setStatus(btn.dataset.task, btn.dataset.next);
      showAlert("alerts", "success", "Delivery status updated.");
      await loadAll();
    } catch (err) {
      onApiError(err);
      await loadAll();   // re-render to get fresh state even if the update failed
      btn.disabled    = false;
      btn.textContent = originalText;
    }
  });

  /* ── boot ────────────────────────────────────────────────────────────── */
  loadAll();
})();
