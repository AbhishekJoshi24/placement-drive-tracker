const authView = document.querySelector("#auth-view");
const dashboardView = document.querySelector("#dashboard-view");
const dashboardLoading = document.querySelector("#dashboard-loading");
const dashboardError = document.querySelector("#dashboard-error");
const dashboardContent = document.querySelector("#dashboard-content");
const authForm = document.querySelector("#auth-form");
const authError = document.querySelector("#auth-error");
const authStatus = document.querySelector("#auth-status");
const chatbotToggle = document.querySelector("#chatbot-toggle");
const chatbotPanel = document.querySelector("#chatbot-panel");
const chatMessagesElement = document.querySelector("#chat-messages");
const chatForm = document.querySelector("#chat-form");
const chatInput = document.querySelector("#chat-input");
const chatSend = document.querySelector("#chat-send");
const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const tokenKey = "trackr-access-token";
const heroWord = document.querySelector("#hero-word");
const heroWords = ["count.", "matter.", "shine.", "happen."];
document.body.classList.add("auth-visible");
document.documentElement.classList.toggle("gsap-enabled", Boolean(window.gsap));
let authMode = "login";
let currentUser;
let drives = [];
let applications = [];
let activeFilter = "all";
let heroWordIndex = 0;
let heroWordInterval;
let heroWordTimeout;
const chatGreeting = "Hi! Ask me to list placement drives, add a company to your tracker, update an application, or answer a placement question.";
let chatHistory = [{ role: "assistant", content: chatGreeting }];
const applicationStages = [
  "Resume submitted",
  "Resume shortlisted",
  "Online assessment",
  "Technical round",
  "HR round",
  "Offer",
  "Rejected",
];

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

function startHeroWordRotation() {
  if (heroWordInterval || prefersReducedMotion.matches) return;
  heroWordInterval = window.setInterval(() => {
    if (!document.body.classList.contains("auth-visible")) return;
    heroWord.classList.add("word-changing");
    heroWordTimeout = window.setTimeout(() => {
      heroWordIndex = (heroWordIndex + 1) % heroWords.length;
      heroWord.textContent = heroWords[heroWordIndex];
      heroWord.classList.remove("word-changing");
    }, 180);
  }, 2600);
}

function stopHeroWordRotation() {
  window.clearInterval(heroWordInterval);
  window.clearTimeout(heroWordTimeout);
  heroWordInterval = undefined;
  heroWord.classList.remove("word-changing");
}

function makeAmbientCardsDraggable() {
  const scene = document.querySelector(".ambient-scene");
  const cards = [...document.querySelectorAll(".coding-ambience > *")].reverse();
  const positions = new WeakMap();
  let drag;

  const interactiveTarget = (target) => target.closest(
    "a, button, input, textarea, select, dialog, [contenteditable='true'], .auth-card, .stat-card, .application-card, .drive-card, .chatbot-panel",
  );
  const cardAt = (x, y) => cards.find((card) => {
    if (getComputedStyle(card).display === "none") return false;
    const bounds = card.getBoundingClientRect();
    return bounds.width && bounds.height
      && x >= bounds.left && x <= bounds.right
      && y >= bounds.top && y <= bounds.bottom;
  });

  document.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || (event.pointerType === "mouse" && event.button !== 0)) return;
    const target = event.target instanceof Element ? event.target : event.target.parentElement;
    if (!target || interactiveTarget(target)) return;
    const card = cardAt(event.clientX, event.clientY);
    if (!card) return;

    const bounds = card.getBoundingClientRect();
    const offset = positions.get(card) ?? { x: 0, y: 0 };
    drag = {
      card,
      pointerId: event.pointerId,
      pointerType: event.pointerType,
      startX: event.clientX,
      startY: event.clientY,
      offset,
      bounds,
    };
    card.classList.add("is-dragging");
    document.body.style.cursor = "grabbing";
    event.preventDefault();
  }, true);

  document.addEventListener("pointermove", (event) => {
    if (!drag) {
      const target = event.target instanceof Element ? event.target : event.target.parentElement;
      document.body.style.cursor = target && !interactiveTarget(target)
        && cardAt(event.clientX, event.clientY) ? "grab" : "";
      return;
    }
    if (drag.pointerId !== event.pointerId) return;
    const sceneBounds = scene.getBoundingClientRect();
    const nextX = drag.offset.x + event.clientX - drag.startX;
    const nextY = drag.offset.y + event.clientY - drag.startY;
    const minX = drag.offset.x + sceneBounds.left - drag.bounds.left;
    const maxX = drag.offset.x + sceneBounds.right - drag.bounds.right;
    const minY = drag.offset.y + sceneBounds.top - drag.bounds.top;
    const maxY = drag.offset.y + sceneBounds.bottom - drag.bounds.bottom;
    const x = Math.max(minX, Math.min(nextX, maxX));
    const y = Math.max(minY, Math.min(nextY, maxY));

    drag.card.style.translate = `${x}px ${y}px`;
    positions.set(drag.card, { x, y });
  });

  const finishDrag = (event) => {
    if (!drag || drag.pointerId !== event.pointerId) return;
    drag.card.classList.remove("is-dragging");
    drag = undefined;
    document.body.style.cursor = cardAt(event.clientX, event.clientY) ? "grab" : "";
  };
  document.addEventListener("pointerup", finishDrag);
  document.addEventListener("pointercancel", finishDrag);
  document.addEventListener("touchmove", (event) => {
    if (drag?.pointerType === "touch") event.preventDefault();
  }, { passive: false });
}

prefersReducedMotion.addEventListener("change", () => {
  if (prefersReducedMotion.matches) {
    stopHeroWordRotation();
  } else if (document.body.classList.contains("auth-visible")) {
    startHeroWordRotation();
  }
});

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
startHeroWordRotation();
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

function appendChatMessage(role, message) {
  const bubble = document.createElement("div");
  bubble.className = `chat-message ${role}`;
  bubble.textContent = message;
  chatMessagesElement.append(bubble);
  chatMessagesElement.scrollTop = chatMessagesElement.scrollHeight;
  return bubble;
}

function appendChatDrives(drives) {
  if (!drives.length) {
    appendChatMessage("assistant", "There are no active placement drives in the list right now.");
    return;
  }
  const list = document.createElement("ul");
  list.className = "chat-drive-list";
  drives.forEach((drive) => {
    const item = document.createElement("li");
    const company = document.createElement("strong");
    company.textContent = `${drive.company} · ${drive.role}`;
    const details = document.createElement("span");
    const deadline = new Date(`${drive.deadline}T00:00:00`).toLocaleDateString();
    details.textContent = `${deadline} · ${drive.eligible ? "Eligible" : "Check eligibility"}`;
    item.append(company, details);
    list.append(item);
  });
  chatMessagesElement.append(list);
  chatMessagesElement.scrollTop = chatMessagesElement.scrollHeight;
}

function appendPendingChatAction(action) {
  const card = document.createElement("div");
  card.className = "chat-action-card";
  const summary = document.createElement("p");
  if (action.type === "add_application") {
    summary.textContent = `Add ${action.company}${action.role ? ` · ${action.role}` : ""} to your tracker?`;
  } else if (action.type === "update_application") {
    const application = applications.find((item) => item.id === action.application_id);
    const company = application?.company || "this application";
    const updates = [
      action.current_stage ? `stage: ${action.current_stage}` : "",
      action.note ? `note: ${action.note}` : "",
    ].filter(Boolean).join(" · ");
    summary.textContent = `Update ${company} (${updates})?`;
  } else {
    const application = applications.find((item) => item.id === action.application_id);
    summary.textContent = `Delete ${application?.company || "this application"} from your tracker? This cannot be undone.`;
  }
  const buttons = document.createElement("div");
  buttons.className = "chat-action-buttons";
  const confirm = document.createElement("button");
  confirm.type = "button";
  confirm.className = action.type === "delete_application"
    ? "chat-action-confirm danger"
    : "chat-action-confirm";
  confirm.textContent = action.type === "delete_application"
    ? "Delete company"
    : "Confirm and save";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "chat-action-cancel";
  cancel.textContent = "Cancel";
  confirm.addEventListener("click", async () => {
    confirm.disabled = true;
    cancel.disabled = true;
    try {
      const result = await api("/api/chat/actions", {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      if (action.type === "delete_application") {
        applications = applications.filter(
          (application) => application.id !== action.application_id,
        );
      } else {
        const savedIndex = applications.findIndex(
          (application) => application.id === result.application.id,
        );
        if (savedIndex < 0) {
          applications = [...applications, result.application];
        } else {
          applications = applications.map((application) =>
            application.id === result.application.id ? result.application : application,
          );
        }
      }
      renderApplications();
      chatHistory.push(
        { role: "user", content: "I confirmed the proposed tracker change." },
        { role: "assistant", content: result.message },
      );
      card.remove();
      appendChatMessage("assistant", result.message);
    } catch (error) {
      if (sessionStorage.getItem(tokenKey)) {
        appendChatMessage("assistant", `${error.message} Check your tracker before retrying.`);
      }
      confirm.disabled = false;
      cancel.disabled = false;
    }
  });
  cancel.addEventListener("click", () => {
    chatHistory.push(
      { role: "user", content: "I cancelled the proposed tracker change." },
      { role: "assistant", content: "Cancelled. No tracker change was made." },
    );
    card.remove();
    appendChatMessage("assistant", "Cancelled. No tracker change was made.");
  });
  buttons.append(confirm, cancel);
  card.append(summary, buttons);
  chatMessagesElement.append(card);
  chatMessagesElement.scrollTop = chatMessagesElement.scrollHeight;
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = chatInput.value.trim();
  if (!content) return;

  chatHistory.push({ role: "user", content });
  appendChatMessage("user", content);
  chatInput.value = "";
  chatSend.disabled = true;
  const pending = appendChatMessage("assistant", "Thinking…");
  pending.classList.add("pending");
  try {
    const messages = chatHistory.slice(-12);
    if (messages[0]?.role !== "user") messages.shift();
    const result = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ messages }),
    });
    pending.remove();
    chatHistory.push({ role: "assistant", content: result.message });
    appendChatMessage("assistant", result.message);
    if (result.drives.length) appendChatDrives(result.drives);
    if (result.pending_action) appendPendingChatAction(result.pending_action);
  } catch (error) {
    pending.remove();
    if (sessionStorage.getItem(tokenKey)) {
      chatHistory.push({ role: "assistant", content: error.message });
      appendChatMessage("assistant", error.message);
    }
  } finally {
    chatSend.disabled = false;
    chatInput.focus();
  }
});

chatbotToggle.addEventListener("click", () => {
  chatbotPanel.hidden = !chatbotPanel.hidden;
  chatbotToggle.setAttribute("aria-expanded", String(!chatbotPanel.hidden));
  if (!chatbotPanel.hidden) chatInput.focus();
});

document.querySelector("#chatbot-close").addEventListener("click", () => {
  chatbotPanel.hidden = true;
  chatbotToggle.setAttribute("aria-expanded", "false");
  chatbotToggle.focus();
});

function resetChat() {
  chatHistory = [{ role: "assistant", content: chatGreeting }];
  chatMessagesElement.replaceChildren();
  appendChatMessage("assistant", chatGreeting);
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
  stopHeroWordRotation();
  chatbotToggle.hidden = true;
  chatbotPanel.hidden = true;
  chatbotToggle.setAttribute("aria-expanded", "false");
  document.body.classList.remove("auth-visible");
  document.body.classList.add("dashboard-visible");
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
    [drives, applications] = await Promise.all([
      api("/api/drives"),
      api("/api/applications"),
    ]);
    document.querySelector("#logout-button").hidden = false;
    chatbotToggle.hidden = false;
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
  document.body.classList.remove("dashboard-visible");
  document.body.classList.add("auth-visible");
  startHeroWordRotation();
  currentUser = undefined;
  if (authMode !== "login") setAuthMode("login");
  dashboardView.hidden = true;
  dashboardLoading.hidden = true;
  dashboardError.hidden = true;
  dashboardContent.hidden = true;
  authView.hidden = false;
  document.querySelector("#logout-button").hidden = true;
  chatbotPanel.hidden = true;
  chatbotToggle.hidden = true;
  chatbotToggle.setAttribute("aria-expanded", "false");
  resetChat();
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
  renderApplications();
}

function renderApplications() {
  const list = document.querySelector("#application-list");
  list.replaceChildren();
  document.querySelector("#application-count").textContent = String(applications.length);
  document.querySelector("#application-empty").hidden = applications.length > 0;
  applications.forEach((application) => list.append(createApplicationCard(application)));
}

function createApplicationCard(application) {
  const card = document.createElement("article");
  card.className = "application-card";
  card.dataset.applicationId = String(application.id);
  const toggle = document.createElement("button");
  toggle.className = "application-toggle";
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", "false");
  const mark = document.createElement("span");
  mark.className = "company-mark";
  mark.textContent = application.company.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("");
  const summary = document.createElement("span");
  summary.className = "application-summary";
  const company = document.createElement("strong");
  company.textContent = application.company;
  const role = document.createElement("span");
  role.textContent = application.role || "Role not specified";
  summary.append(company, role);
  const stage = document.createElement("span");
  stage.className = "application-stage";
  stage.textContent = application.current_stage;
  const arrow = document.createElement("span");
  arrow.className = "application-arrow";
  arrow.textContent = "⌄";
  toggle.append(mark, summary, stage, arrow);

  const panel = document.createElement("div");
  panel.className = "application-panel";
  panel.hidden = true;
  const progress = document.createElement("ol");
  progress.className = "stage-progress";
  applicationStages.forEach((stageName) => {
    const item = document.createElement("li");
    item.textContent = stageName;
    if (stageName === application.current_stage) item.classList.add("current");
    if (application.current_stage !== "Rejected" &&
        applicationStages.indexOf(stageName) < applicationStages.indexOf(application.current_stage)) {
      item.classList.add("completed");
    }
    progress.append(item);
  });
  const form = document.createElement("form");
  form.className = "progress-form";
  const stageField = document.createElement("div");
  stageField.className = "field";
  const stageLabel = document.createElement("label");
  stageLabel.textContent = "Where are you in the process?";
  const stageSelect = document.createElement("select");
  stageSelect.name = "current_stage";
  stageSelect.className = "application-stage-select";
  applicationStages.forEach((stageName) => {
    const option = document.createElement("option");
    option.value = stageName;
    option.textContent = stageName;
    option.selected = stageName === application.current_stage;
    stageSelect.append(option);
  });
  stageField.append(stageLabel, stageSelect);
  const noteField = document.createElement("div");
  noteField.className = "field";
  const noteLabel = document.createElement("label");
  noteLabel.textContent = "Quick update";
  const noteInput = document.createElement("input");
  noteInput.type = "text";
  noteInput.name = "note";
  noteInput.maxLength = 240;
  noteInput.placeholder = "e.g. OA scheduled for Friday";
  noteInput.value = application.note || "";
  noteField.append(noteLabel, noteInput);
  const saveButton = document.createElement("button");
  saveButton.className = "profile-button progress-save";
  saveButton.type = "submit";
  saveButton.textContent = "Save progress";
  form.append(stageField, noteField, saveButton);
  form.addEventListener("submit", (event) => saveApplicationProgress(event, application.id, saveButton));
  toggle.addEventListener("click", () => {
    const expanded = toggle.getAttribute("aria-expanded") === "true";
    toggle.setAttribute("aria-expanded", String(!expanded));
    panel.hidden = expanded;
  });
  panel.append(progress, form);
  card.append(toggle, panel);
  return card;
}

async function saveApplicationProgress(event, applicationId, button) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  button.disabled = true;
  try {
    const updated = await api(`/api/applications/${applicationId}`, {
      method: "PATCH",
      body: JSON.stringify({
        current_stage: form.get("current_stage"),
        note: form.get("note"),
      }),
    });
    applications = applications.map((application) =>
      application.id === applicationId ? updated : application
    );
    renderApplications();
    const updatedCard = [...document.querySelectorAll(".application-card")]
      .find((card) => card.dataset.applicationId === String(updated.id));
    if (updatedCard) {
      const updatedToggle = updatedCard.querySelector(".application-toggle");
      updatedToggle.setAttribute("aria-expanded", "true");
      updatedCard.querySelector(".application-panel").hidden = false;
    }
    showToast("Application progress saved.");
  } catch (error) {
    showToast(error.message);
    button.disabled = false;
  }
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

const applicationDialog = document.querySelector("#application-dialog");
document.querySelector("#add-application").addEventListener("click", () => {
  document.querySelector("#application-form").reset();
  document.querySelector("#application-error").textContent = "";
  applicationDialog.showModal();
  document.querySelector("#application-company").focus();
});

document.querySelector("#application-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const button = document.querySelector("#application-submit");
  button.disabled = true;
  try {
    const application = await api("/api/applications", {
      method: "POST",
      body: JSON.stringify({
        company: form.get("company"),
        role: form.get("role"),
      }),
    });
    applications.unshift(application);
    renderApplications();
    applicationDialog.close();
    showToast(`${application.company} added to your tracker.`);
  } catch (error) {
    document.querySelector("#application-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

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
    applications = await api("/api/applications");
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

makeAmbientCardsDraggable();
