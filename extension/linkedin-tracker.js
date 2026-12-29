const confirmationPattern =
  /\b(?:your application|application)\s+(?:(?:has been|was|is)\s+)?(?:successfully\s+)?(?:sent|submitted)(?:\s+successfully)?\b/i;
let lastPageUrl = location.href;
let reportedConfirmation = false;
let inspectionTimer;
let toastTimer;

function firstVisibleText(selectors) {
  for (const selector of selectors) {
    const element = document.querySelector(selector);
    const text = element?.innerText?.trim();
    if (text) return text;
  }
  return "";
}

function showSyncStatus(message, isError = false) {
  let toast = document.querySelector("#trackr-extension-sync-status");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "trackr-extension-sync-status";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    toast.style.cssText = [
      "all:initial",
      "position:fixed",
      "top:18px",
      "right:18px",
      "z-index:2147483647",
      "max-width:360px",
      "padding:12px 16px",
      "border-radius:10px",
      "background:#123b2b",
      "color:#fff",
      "box-shadow:0 6px 24px #0004",
      "font:600 14px/1.4 system-ui,sans-serif",
    ].join(";");
    document.documentElement.append(toast);
  }
  toast.textContent = message;
  toast.style.background = isError ? "#8f2727" : "#123b2b";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.remove(), 7000);
}

function inspectForConfirmation() {
  const currentUrl = location.href;
  if (currentUrl !== lastPageUrl) {
    lastPageUrl = currentUrl;
    reportedConfirmation = false;
  }
  if (reportedConfirmation) return;

  const confirmationText = document.body?.innerText || "";
  if (!confirmationPattern.test(confirmationText)) return;

  const role = firstVisibleText([
    ".job-details-jobs-unified-top-card__job-title",
    ".jobs-unified-top-card__job-title",
    "h1",
  ]);
  const company = firstVisibleText([
    ".job-details-jobs-unified-top-card__company-name",
    ".jobs-unified-top-card__company-name",
    "[data-test='company-name']",
  ]);
  if (!role || !company) return;

  const sourceUrl = new URL(currentUrl);
  sourceUrl.search = "";
  sourceUrl.hash = "";
  reportedConfirmation = true;
  chrome.runtime.sendMessage({
    type: "LINKEDIN_APPLICATION_CONFIRMED",
    company,
    role,
    sourceUrl: sourceUrl.href,
  }).then((response) => {
    if (!response?.ok) {
      showSyncStatus(response?.error || "Could not sync this application to Trackr.", true);
      return;
    }
    showSyncStatus(
      response.result.duplicate
        ? `${company} is already in your Trackr applications.`
        : `${company} · ${role} added to Trackr as Resume submitted.`,
    );
  }).catch((error) => {
    showSyncStatus(`Trackr sync failed: ${error.message}`, true);
  });
}

function scheduleInspection() {
  clearTimeout(inspectionTimer);
  inspectionTimer = setTimeout(inspectForConfirmation, 350);
}

const pageObserver = new MutationObserver(scheduleInspection);
pageObserver.observe(document.documentElement, {
  childList: true,
  subtree: true,
  characterData: true,
});
window.addEventListener("popstate", scheduleInspection);
window.addEventListener("hashchange", scheduleInspection);
scheduleInspection();
