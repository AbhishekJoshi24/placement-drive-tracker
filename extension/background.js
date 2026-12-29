const API_ORIGIN = "https://placement-drive-tracker.onrender.com";
const tokenStorageKey = "trackrExtensionToken";

class TrackrRequestError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function apiRequest(path, { method = "GET", body, authenticated = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (authenticated) {
    const saved = await chrome.storage.local.get(tokenStorageKey);
    const token = saved[tokenStorageKey];
    if (!token) throw new TrackrRequestError("Sign in to Trackr from the extension first.", 401);
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_ORIGIN}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) await chrome.storage.local.remove(tokenStorageKey);
    throw new TrackrRequestError(
      result.detail || `Trackr request failed (${response.status}).`,
      response.status,
    );
  }
  return result;
}

async function handleTrackrRequest(message) {
  switch (message.operation) {
    case "login": {
      const result = await apiRequest("/api/auth/login", {
        method: "POST",
        body: message.body,
        authenticated: false,
      });
      await chrome.storage.local.set({ [tokenStorageKey]: result.access_token });
      return { signedIn: true };
    }
    case "profile":
      return apiRequest("/api/me");
    case "create_application":
      return apiRequest("/api/applications", {
        method: "POST",
        body: message.body,
      });
    case "logout":
      await chrome.storage.local.remove(tokenStorageKey);
      return { signedOut: true };
    default:
      throw new TrackrRequestError("Unsupported Trackr operation.", 400);
  }
}

function isLinkedInHost(hostname) {
  return hostname === "linkedin.com" || hostname.endsWith(".linkedin.com");
}

function normalizedLinkedInJobUrl(value) {
  const url = new URL(value);
  if (url.protocol !== "https:" || !isLinkedInHost(url.hostname.toLowerCase())) {
    return null;
  }
  const jobId = url.pathname.match(/\/jobs\/view\/(\d+)/)?.[1];
  url.search = "";
  url.hash = "";
  if (jobId) url.pathname = `/jobs/view/${jobId}/`;
  return url.href;
}

function canonicalJobUrl(value) {
  const url = normalizedLinkedInJobUrl(value);
  if (!url) {
    throw new TrackrRequestError("Only LinkedIn job links can be auto-tracked.", 400);
  }
  return url;
}

async function handleLinkedInConfirmation(message, sender) {
  const senderUrl = sender.url || sender.tab?.url;
  if (typeof message.sourceUrl !== "string" ||
      typeof message.company !== "string" ||
      typeof message.role !== "string") {
    throw new TrackrRequestError("LinkedIn did not provide valid job details.", 400);
  }
  if (!senderUrl || canonicalJobUrl(senderUrl) !== canonicalJobUrl(message.sourceUrl)) {
    throw new TrackrRequestError("The LinkedIn job page could not be verified.", 400);
  }
  const company = message.company.trim();
  const role = message.role.trim();
  if (!company || company.length > 120 || !role || role.length > 160) {
    throw new TrackrRequestError("LinkedIn did not provide a valid company and role.", 400);
  }

  const sourceUrl = canonicalJobUrl(message.sourceUrl);
  const applications = await apiRequest("/api/applications");
  const existing = applications.find(
    (application) => application.source_url
      && normalizedLinkedInJobUrl(application.source_url) === sourceUrl,
  );
  if (existing) return { duplicate: true, application: existing };

  const application = await apiRequest("/api/applications", {
    method: "POST",
    body: {
      company,
      role,
      source_url: sourceUrl,
      applied_via: "LinkedIn",
    },
  });
  return { duplicate: false, application };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id) return;

  let operation;
  if (message?.type === "TRACKR_REQUEST") {
    operation = handleTrackrRequest(message);
  } else if (message?.type === "LINKEDIN_APPLICATION_CONFIRMED") {
    operation = handleLinkedInConfirmation(message, sender);
  } else {
    return;
  }

  operation.then(
    (result) => sendResponse({ ok: true, result }),
    (error) => sendResponse({
      ok: false,
      error: error.message,
      status: error.status,
    }),
  );
  return true;
});
