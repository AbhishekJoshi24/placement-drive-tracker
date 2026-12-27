const authView = document.querySelector("#auth-view");
const dashboardView = document.querySelector("#dashboard-view");
const dashboardLoading = document.querySelector("#dashboard-loading");
const dashboardError = document.querySelector("#dashboard-error");
const dashboardContent = document.querySelector("#dashboard-content");
const authForm = document.querySelector("#auth-form");
const authError = document.querySelector("#auth-error");
const authStatus = document.querySelector("#auth-status");
const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const tokenKey = "trackr-access-token";
document.documentElement.classList.toggle("gsap-enabled", Boolean(window.gsap));
let authMode = "login";
let currentUser;
let drives = [];
let activeFilter = "all";

document.querySelector("#today-label").textContent = new Intl.DateTimeFormat("en", {
  weekday: "short",
  month: "short",
  day: "numeric",
}).format(new Date());

document.querySelectorAll(".auth-tab").forEach((tab) => {
  tab.addEventListener("click", () => setAuthMode(tab.dataset.mode));
});

function animateAuthEntrance() {
  if (!window.gsap || prefersReducedMotion.matches) return;
  window.gsap.timeline({ defaults: { ease: "power3.out" } })
    .from(".auth-copy", { autoAlpha: 0, x: -22, duration: 0.65 })
    .from(".auth-card", { autoAlpha: 0, y: 20, scale: 0.985, duration: 0.6 }, "-=0.42")
    .from(".auth-card .field, .auth-card .auth-submit, .auth-card .form-footnote", {
      autoAlpha: 0,
      y: 9,
      duration: 0.32,
      stagger: 0.07,
    }, "-=0.3");
}

function animateDashboardEntrance() {
  if (!window.gsap || prefersReducedMotion.matches) return;
  window.gsap.timeline({ defaults: { ease: "power2.out" } })
    .from("#dashboard-content .welcome-row", { autoAlpha: 0, y: 14, duration: 0.4 })
    .from("#dashboard-content .stat-card", {
      autoAlpha: 0,
      y: 16,
      duration: 0.38,
      stagger: 0.09,
    }, "-=0.18")
    .from("#dashboard-content .section-heading", { autoAlpha: 0, y: 10, duration: 0.3 }, "-=0.12");
}

function animateDriveCards() {
  const list = document.querySelector("#drive-list");
  const cards = list.querySelectorAll(".drive-card");
  const canAnimate = window.gsap && !prefersReducedMotion.matches;
  list.classList.toggle("gsap-ready", Boolean(canAnimate));
  if (canAnimate && cards.length) {
    window.gsap.fromTo(
      cards,
      { autoAlpha: 0, y: 12 },
      { autoAlpha: 1, y: 0, duration: 0.38, stagger: 0.08, ease: "power2.out" },
    );
  }
}

const themeToggle = document.querySelector("#theme-toggle");
function syncThemeToggle() {
  const dark = document.documentElement.dataset.theme === "dark";
  const label = `Switch to ${dark ? "light" : "dark"} mode`;
  themeToggle.setAttribute("aria-label", label);
  themeToggle.title = label;
  themeToggle.querySelector(".theme-icon").textContent = dark ? "☀" : "☾";
  document.querySelector('meta[name="theme-color"]').content = dark ? "#080e1b" : "#f4f6f3";
}

syncThemeToggle();
themeToggle.addEventListener("click", () => {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = nextTheme;
  syncThemeToggle();
  try {
    localStorage.setItem("trackr-theme", nextTheme);
  } catch {
    showToast("Theme changed for this visit; browser storage is unavailable.");
  }
  if (window.gsap && !prefersReducedMotion.matches) {
    window.gsap.fromTo(".theme-icon", { rotation: -35, scale: 0.7 }, {
      rotation: 0,
      scale: 1,
      duration: 0.38,
      ease: "back.out(2)",
      clearProps: "transform",
    });
  }
});

animateAuthEntrance();
window.addEventListener("load", () => {
  if (window.gsap) {
    const gsapWasReady = document.documentElement.classList.contains("gsap-enabled");
    document.documentElement.classList.add("gsap-enabled");
    if (!gsapWasReady && !prefersReducedMotion.matches && !sessionStorage.getItem(tokenKey)) {
      animateAuthEntrance();
    }
  }
});

function setAuthMode(mode) {
  authMode = mode;
  const registering = mode === "register";
  document.querySelectorAll(".auth-tab").forEach((tab) => {
    tab.classList.toggle("selected", tab.dataset.mode === mode);
  });
  document.querySelector("#auth-title").textContent = registering ? "Create your account" : "Welcome back";
  document.querySelector("#auth-subtitle").textContent = registering
    ? "A few details. Then your opportunities are all in one place."
    : "Pick up where your next opportunity begins.";
  document.querySelector("#name-field").hidden = !registering;
  document.querySelector("#profile-fields").hidden = !registering;
  document.querySelector("#full-name").required = registering;
  document.querySelector("#batch").required = registering;
  document.querySelector("#cgpa").required = registering;
  document.querySelector("#password").autocomplete = registering ? "new-password" : "current-password";
  document.querySelector("#auth-submit").innerHTML = registering
    ? 'Create your account <span>→</span>'
    : 'Log in to your dashboard <span>→</span>';
  authError.textContent = "";
  authStatus.textContent = "";
  if (window.gsap && !prefersReducedMotion.matches) {
    window.gsap.fromTo("#auth-card-content", { autoAlpha: 0.7, y: 5 }, {
      autoAlpha: 1,
      y: 0,
      duration: 0.28,
      ease: "power2.out",
    });
  }
}

async function api(path, options = {}) {
  const token = sessionStorage.getItem(tokenKey);
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  const body = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    if (response.status === 401 && token) {
      sessionStorage.removeItem(tokenKey);
      showAuth();
    }
    const detail = body?.detail;
    const message = Array.isArray(detail)
      ? detail.map((issue) => issue.msg).filter(Boolean).join(" ")
      : typeof detail === "string"
        ? detail
        : "Something went wrong. Please try again.";
    throw new Error(message);
  }
  return body;
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  authError.textContent = "";
  const form = new FormData(authForm);
  const payload = {
    email: form.get("email"),
    password: form.get("password"),
  };
  if (authMode === "register") {
    payload.full_name = form.get("full_name");
    payload.batch = Number(form.get("batch"));
    payload.cgpa = Number(form.get("cgpa"));
  }
  const button = document.querySelector("#auth-submit");
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  authStatus.textContent = authMode === "register" ? "Setting up your account…" : "Checking your details…";
  if (window.gsap && !prefersReducedMotion.matches) {
    window.gsap.fromTo(button, { scale: 0.985 }, { scale: 1, duration: 0.35, ease: "back.out(2)" });
  }
  try {
    const result = await api(`/api/auth/${authMode === "register" ? "register" : "login"}`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    sessionStorage.setItem(tokenKey, result.access_token);
    authForm.reset();
    await showDashboard();
  } catch (error) {
    authError.textContent = error.message;
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
    authStatus.textContent = "";
  }
});

async function showDashboard() {
  authView.hidden = true;
  dashboardView.hidden = false;
  dashboardLoading.hidden = false;
  dashboardError.hidden = true;
  dashboardContent.hidden = true;
  if (window.gsap && !prefersReducedMotion.matches) {
    window.gsap.fromTo(
      "#dashboard-loading > p, #dashboard-loading .loading-skeleton",
      { autoAlpha: 0, y: 8 },
      { autoAlpha: 1, y: 0, duration: 0.3, stagger: 0.08, ease: "power2.out" },
    );
  }
  try {
    currentUser = await api("/api/me");
    drives = await api("/api/drives");
    document.querySelector("#logout-button").hidden = false;
    dashboardLoading.hidden = true;
    dashboardContent.hidden = false;
    renderDashboard();
    animateDashboardEntrance();
  } catch (error) {
    dashboardLoading.hidden = true;
    if (!sessionStorage.getItem(tokenKey)) {
      showAuth();
      return;
    }
    document.querySelector("#logout-button").hidden = false;
    dashboardError.hidden = false;
    document.querySelector("#dashboard-error-message").textContent = error.message;
  }
}

function showAuth() {
  currentUser = undefined;
  if (authMode !== "login") setAuthMode("login");
  dashboardView.hidden = true;
  dashboardLoading.hidden = true;
  dashboardError.hidden = true;
  dashboardContent.hidden = true;
  authView.hidden = false;
  document.querySelector("#logout-button").hidden = true;
}

function renderDashboard() {
  const firstName = currentUser.full_name.trim().split(/\s+/)[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";
  document.querySelector("#welcome-title").textContent = `Good ${greeting}, ${firstName}.`;
  document.querySelector("#avatar").textContent = firstName.charAt(0).toUpperCase();
  document.querySelector("#profile-stat").textContent = `${currentUser.cgpa.toFixed(2)} CGPA`;
  document.querySelector("#profile-foot").textContent = `Class of ${currentUser.batch}`;
  const today = new Date();
  const startOfToday = new Date(today.toDateString());
  const eligibleDrives = drives.filter((drive) =>
    drive.eligible && new Date(`${drive.deadline}T00:00:00`) >= startOfToday
  );
  const closingSoon = drives.filter((drive) => {
    const days = (new Date(`${drive.deadline}T00:00:00`) - startOfToday) / 86400000;
    return days >= 0 && days <= 30;
  });
  document.querySelector("#eligible-count").textContent = String(eligibleDrives.length).padStart(2, "0");
  document.querySelector("#closing-count").textContent = String(closingSoon.length).padStart(2, "0");
  renderDrives();
}

function renderDrives() {
  const visible = drives.filter((drive) => activeFilter === "all" || drive.eligible);
  document.querySelector("#drive-count").textContent = String(visible.length);
  document.querySelector("#empty-state").hidden = visible.length > 0;
  const list = document.querySelector("#drive-list");
  list.replaceChildren();
  visible.forEach((drive, index) => list.append(createDriveCard(drive, index)));
  animateDriveCards();
}

function createDriveCard(drive, index) {
  const card = document.createElement("article");
  card.className = `drive-card${drive.eligible ? "" : " drive-card-muted"}`;
  const deadline = new Date(`${drive.deadline}T00:00:00`);
  const daysLeft = Math.ceil((deadline - new Date(new Date().toDateString())) / 86400000);
  const urgency = daysLeft <= 7 ? "urgent" : "";
  const initials = drive.company.split(/\s+/).slice(0, 2).map((part) => part[0]).join("");
  const packageText = drive.package_lpa == null ? "Not listed" : `${drive.package_lpa.toFixed(1)} LPA`;
  card.innerHTML = `
    <div class="company-mark mark-${index % 4}">${escapeHtml(initials)}</div>
    <div class="drive-main">
      <div class="drive-title-row"><h3>${escapeHtml(drive.role)}</h3><span class="eligibility-pill ${drive.eligible ? "pill-eligible" : "pill-not-eligible"}">${drive.eligible ? "✓  Eligible" : "Not eligible"}</span></div>
      <div class="company-name">${escapeHtml(drive.company)}</div>
      <p class="drive-description">${escapeHtml(drive.description)}</p>
      <div class="drive-meta"><span>◈ &nbsp;${escapeHtml(packageText)}</span><span>◎ &nbsp;Min. ${drive.min_cgpa.toFixed(1)} CGPA</span><span>⌑ &nbsp;${drive.eligible_batches.length ? `Batch ${drive.eligible_batches.map(escapeHtml).join(", ")}` : "All batches"}</span></div>
      ${drive.eligibility_note ? `<p class="eligibility-note">${escapeHtml(drive.eligibility_note)}</p>` : ""}
    </div>
    <div class="drive-action"><div class="deadline-label">APPLICATION DEADLINE</div><div class="deadline-date">${deadline.toLocaleDateString("en", { month: "short", day: "numeric" })}</div><div class="deadline-countdown ${urgency}">${daysLeft < 0 ? "Closed" : daysLeft === 0 ? "Closes today" : `${daysLeft} days left`}</div><button class="reminder-button" data-drive-id="${drive.id}">♧ &nbsp;Remind me</button></div>`;
  card.querySelector(".reminder-button").addEventListener("click", (event) => scheduleReminder(event.currentTarget, drive.id));
  return card;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

async function scheduleReminder(button, driveId) {
  button.disabled = true;
  try {
    const result = await api(`/api/drives/${driveId}/reminders`, { method: "POST" });
    const scheduled = new Date(result.scheduled_for).toLocaleString("en", {
      month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    });
    button.textContent = "✓  Reminder set";
    showToast(result.confirmation_queued
      ? `Confirmation email queued. Your follow-up reminder is set for ${scheduled}.`
      : `Reminder already set for ${scheduled}; confirmation was already queued.`);
  } catch (error) {
    showToast(error.message);
    button.disabled = false;
  }
}

document.querySelectorAll(".filter-button").forEach((button) => {
  button.addEventListener("click", () => {
    activeFilter = button.dataset.filter;
    document.querySelectorAll(".filter-button").forEach((item) => item.classList.toggle("active", item === button));
    renderDrives();
  });
});

document.querySelector("#logout-button").addEventListener("click", () => {
  sessionStorage.removeItem(tokenKey);
  showAuth();
});

document.querySelector("#retry-dashboard").addEventListener("click", showDashboard);

const profileDialog = document.querySelector("#profile-dialog");
document.querySelector("#edit-profile").addEventListener("click", () => {
  document.querySelector("#edit-name").value = currentUser.full_name;
  document.querySelector("#edit-batch").value = currentUser.batch;
  document.querySelector("#edit-cgpa").value = currentUser.cgpa;
  document.querySelector("#profile-error").textContent = "";
  profileDialog.showModal();
});

document.querySelector("#profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    currentUser = await api("/api/me", {
      method: "PATCH",
      body: JSON.stringify({
        full_name: form.get("full_name"),
        batch: Number(form.get("batch")),
        cgpa: Number(form.get("cgpa")),
      }),
    });
    drives = await api("/api/drives");
    profileDialog.close();
    renderDashboard();
    showToast("Profile and eligibility updated.");
  } catch (error) {
    document.querySelector("#profile-error").textContent = error.message;
  }
});

let toastTimeout;
function showToast(message) {
  const toast = document.querySelector("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => toast.classList.remove("visible"), 3600);
}

if (sessionStorage.getItem(tokenKey)) {
  showDashboard();
}
