const loginForm = document.querySelector("#login-form");
const jobView = document.querySelector("#job-view");
const jobForm = document.querySelector("#job-form");
const statusMessage = document.querySelector("#status");
const readPageButton = document.querySelector("#read-page");
const signedInAs = document.querySelector("#signed-in-as");

function showStatus(message, isError = false) {
  statusMessage.textContent = message;
  statusMessage.classList.toggle("error", isError);
}

async function request(operation, body) {
  const response = await chrome.runtime.sendMessage({
    type: "TRACKR_REQUEST",
    operation,
    body,
  });
  if (!response?.ok) {
    const error = new Error(response?.error || "Trackr request failed.");
    error.status = response?.status;
    throw error;
  }
  return response.result;
}

function showLogin() {
  loginForm.hidden = false;
  jobView.hidden = true;
}

function showJobForm(email) {
  loginForm.hidden = true;
  jobView.hidden = false;
  signedInAs.textContent = `Signed in as ${email}`;
}

async function signOut() {
  await request("logout");
  showLogin();
}

async function start() {
  try {
    const profile = await request("profile");
    showJobForm(profile.email);
  } catch (error) {
    showLogin();
    if (error.status === 401) {
      showStatus("Please log in again to enable automatic tracking.", true);
    } else {
      showStatus(error.message, true);
    }
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submitButton = loginForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  showStatus("");
  try {
    const formData = new FormData(loginForm);
    await request("login", {
      email: formData.get("email"),
      password: formData.get("password"),
    });
    const profile = await request("profile");
    loginForm.reset();
    showJobForm(profile.email);
    showStatus("Signed in. LinkedIn Easy Apply confirmations will sync automatically.");
  } catch (error) {
    showStatus(error.message, true);
  } finally {
    submitButton.disabled = false;
  }
});

async function readJobFromCurrentPage() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id || !tab.url) {
    throw new Error("Could not read the active tab.");
  }
  const pageUrl = new URL(tab.url);
  const host = pageUrl.hostname.toLowerCase();
  const supportedSite = host === "linkedin.com"
    || host.endsWith(".linkedin.com")
    || host === "wellfound.com"
    || host.endsWith(".wellfound.com");
  if (!supportedSite) {
    throw new Error("Open a LinkedIn or Wellfound job listing first.");
  }

  const [result] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const host = location.hostname.toLowerCase();
      const firstText = (selectors) => {
        for (const selector of selectors) {
          const element = document.querySelector(selector);
          const text = element?.innerText?.trim();
          if (text) return text;
        }
        return "";
      };
      const isLinkedIn = host.includes("linkedin");
      const role = firstText([
        "h1",
        "[data-test='JobTitle']",
        "[data-test='job-title']",
      ]) || document.title.split("|")[0].trim();
      const company = isLinkedIn
        ? firstText([
          ".job-details-jobs-unified-top-card__company-name",
          ".jobs-unified-top-card__company-name",
          "[data-test='company-name']",
        ])
        : firstText([
          "[data-test='StartupHeader-name']",
          "[data-test='company-name']",
          "a[href*='/company/']",
        ]);
      return { role, company, sourceUrl: location.href };
    },
  });
  return result?.result || {};
}

readPageButton.addEventListener("click", async () => {
  showStatus("");
  delete jobForm.dataset.sourceUrl;
  jobForm.elements.company.value = "";
  jobForm.elements.role.value = "";
  try {
    const job = await readJobFromCurrentPage();
    if (job.role) jobForm.elements.role.value = job.role;
    if (job.company) jobForm.elements.company.value = job.company;
    jobForm.dataset.sourceUrl = job.sourceUrl;
    showStatus("Review the details, then save the application.");
  } catch (error) {
    showStatus(error.message, true);
  }
});

document.querySelector("#quick-save").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  showStatus("");
  try {
    const job = await readJobFromCurrentPage();
    if (!job.company || !job.role) {
      throw new Error("Could not detect the company and role. Use the form below to review them.");
    }
    await request("create_application", {
      company: job.company,
      role: job.role,
      source_url: job.sourceUrl,
    });
    showStatus("Application saved to your tracker.");
  } catch (error) {
    if (error.status === 401) await signOut();
    showStatus(error.message, true);
  } finally {
    button.disabled = false;
  }
});

jobForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submitButton = jobForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  showStatus("");
  try {
    const formData = new FormData(jobForm);
    const ctc = formData.get("ctc");
    await request("create_application", {
      company: formData.get("company"),
      role: formData.get("role"),
      expected_ctc_lpa: ctc ? Number(ctc) : null,
      source_url: jobForm.dataset.sourceUrl || undefined,
    });
    jobForm.reset();
    delete jobForm.dataset.sourceUrl;
    showStatus("Application saved to your tracker.");
  } catch (error) {
    if (error.status === 401) await signOut();
    showStatus(error.message, true);
  } finally {
    submitButton.disabled = false;
  }
});

document.querySelector("#logout").addEventListener("click", async () => {
  await signOut();
  showStatus("Logged out.");
});

start().catch((error) => showStatus(error.message, true));
