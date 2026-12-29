const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const extensionPath = path.join(__dirname, "..", "extension");

function runLinkedInTracker(pageText) {
  const messages = [];
  let observer;
  let toast;
  const elements = {
    ".job-details-jobs-unified-top-card__job-title": {
      innerText: "Software Engineer",
    },
    ".job-details-jobs-unified-top-card__company-name": {
      innerText: "Acme",
    },
  };
  const document = {
    body: { innerText: pageText },
    documentElement: { append(element) { toast = element; } },
    querySelector(selector) {
      if (selector === "#trackr-extension-sync-status") return toast || null;
      return elements[selector] || null;
    },
    createElement() {
      return {
        style: {},
        setAttribute() {},
        remove() { toast = null; },
      };
    },
  };
  class MutationObserver {
    constructor(callback) {
      observer = callback;
    }

    observe() {}
  }
  const context = {
    chrome: {
      runtime: {
        sendMessage(message) {
          messages.push(message);
          return Promise.resolve({ ok: true, result: { duplicate: false } });
        },
      },
    },
    document,
    location: { href: "https://www.linkedin.com/jobs/view/123/?trackingId=test" },
    window: { addEventListener() {} },
    MutationObserver,
    URL,
    setTimeout(callback) {
      callback();
      return 1;
    },
    clearTimeout() {},
  };
  vm.runInNewContext(
    fs.readFileSync(path.join(extensionPath, "linkedin-tracker.js"), "utf8"),
    context,
  );
  return { messages, triggerMutation: () => observer() };
}

test("LinkedIn tracker sends one event only after an application confirmation", async () => {
  const tracker = runLinkedInTracker("Your application was sent to Acme.");
  tracker.triggerMutation();
  await new Promise(setImmediate);

  assert.equal(tracker.messages.length, 1);
  assert.equal(tracker.messages[0].company, "Acme");
  assert.equal(tracker.messages[0].role, "Software Engineer");
  assert.equal(
    tracker.messages[0].sourceUrl,
    "https://www.linkedin.com/jobs/view/123/",
  );
});

test("LinkedIn tracker ignores pages without a submission confirmation", () => {
  const tracker = runLinkedInTracker("Review your application and press Submit.");
  assert.equal(tracker.messages.length, 0);
});

test("background sync deduplicates jobs and rejects non-LinkedIn senders", async () => {
  const stored = new Map();
  const requests = [];
  let applications = [];
  let messageListener;
  const chrome = {
    runtime: {
      id: "test-extension",
      onMessage: {
        addListener(callback) {
          messageListener = callback;
        },
      },
    },
    storage: {
      local: {
        async get(key) {
          return { [key]: stored.get(key) };
        },
        async set(values) {
          for (const [key, value] of Object.entries(values)) {
            stored.set(key, value);
          }
        },
        async remove(key) {
          stored.delete(key);
        },
      },
    },
  };
  const fetch = async (url, options) => {
    requests.push({ url, options });
    let result;
    if (url.endsWith("/api/auth/login")) {
      result = { access_token: "test-token" };
    } else if (options.method === "GET") {
      result = applications;
    } else {
      result = { id: 8, ...JSON.parse(options.body) };
      applications = [result];
    }
    return { ok: true, status: 200, async json() { return result; } };
  };
  vm.runInNewContext(
    fs.readFileSync(path.join(extensionPath, "background.js"), "utf8"),
    { chrome, fetch, URL },
  );
  const send = (message, sender) => new Promise((resolve, reject) => {
    if (!messageListener(message, sender, resolve)) {
      reject(new Error("Expected the extension background to handle this message."));
    }
  });
  const extensionPage = {
    id: "test-extension",
    url: "chrome-extension://test-extension/popup.html",
  };
  await send({
    type: "TRACKR_REQUEST",
    operation: "login",
    body: { email: "student@example.com", password: "password" },
  }, extensionPage);
  const sender = {
    id: "test-extension",
    url: "https://www.linkedin.com/jobs/view/123/?trackingId=page",
  };
  const confirmation = {
    type: "LINKEDIN_APPLICATION_CONFIRMED",
    company: "Acme",
    role: "Software Engineer",
    sourceUrl: "https://www.linkedin.com/jobs/view/123/?trackingId=message",
  };

  const first = await send(confirmation, sender);
  const second = await send(confirmation, sender);
  const posts = requests.filter(
    (request) => request.options.method === "POST"
      && request.url.endsWith("/api/applications"),
  );
  assert.equal(first.result.duplicate, false);
  assert.equal(second.result.duplicate, true);
  assert.equal(posts.length, 1);
  assert.equal(
    JSON.parse(posts[0].options.body).source_url,
    "https://www.linkedin.com/jobs/view/123/",
  );
  assert.equal(JSON.parse(posts[0].options.body).applied_via, "LinkedIn");

  const rejected = await send(confirmation, {
    id: "test-extension",
    url: "https://evil.example/jobs/view/123",
  });
  assert.equal(rejected.ok, false);
});
