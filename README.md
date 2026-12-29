# Placement Drive Tracker

A placement dashboard for students to discover campus drives, track applications, and review their job-search progress.

Students can filter drives by eligibility, track applications from resume submission through interviews and offers, and review analytics. Application data is private to the signed-in account.

The app also includes alerts for new placement drives, a placement assistant, and an admin workspace for authorized placement-cell accounts.

## Live demo

Open the [Placement Drive Tracker](https://placement-drive-tracker.onrender.com).

> **First visit after a quiet period:** Render's free web service may go to sleep when unused. Waking it can take **20–40 seconds**. Please wait for the page to load; this delay is expected and doesn't mean the app is broken.

## Quick walkthrough

1. Choose **Create account** and enter a name, email, graduation batch, CGPA, and password. Use sample values such as batch `2027` and CGPA `7.0` to explore eligibility.
2. In **Drives for you**, compare eligible and ineligible drives, deadlines, roles, and package details.
3. Select **Add a company** to track a job. Open its card to move it through resume, assessment, technical, HR, and offer stages, and add a short progress note.
4. Review **Application analytics** for application totals, response rate, stage funnel, and average entered CTC. Use the dashboard assistant to ask about listed drives or request tracker changes; it asks for confirmation before changing data.
5. To try the browser extension, follow [Chrome extension setup](#chrome-extension).

Placement-admin controls are intentionally limited to accounts allowlisted by the service owner; creating a student account does not grant admin access.

## Stack

- FastAPI + SQLAlchemy + Alembic
- PostgreSQL for student profiles, drive criteria, and scheduled reminder records
- Redis for short-lived eligibility-result caching and the reminder queue
- RQ worker for reminder confirmation and deadline emails
- Gemini-powered placement assistant with confirmed, user-scoped tracker actions
- Responsive HTML/CSS/JavaScript frontend
- Docker Compose for local services

## Requirements

- Docker Desktop with Docker Compose v2
- A modern browser
- For real Gmail delivery: a Google account with 2-Step Verification and a Google App Password

## Run locally with Docker

1. Copy `.env.example` to `.env`. Set `JWT_SECRET` to a unique random value of at least 32 characters and change `POSTGRES_PASSWORD` from its example value.
2. The included Mailpit inbox captures emails locally at [http://localhost:8025](http://localhost:8025). To use Gmail, set these values in `.env`:

   ```dotenv
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_STARTTLS=true
   SMTP_USERNAME=your-address@gmail.com
   SMTP_PASSWORD=your-google-app-password
   MAIL_FROM=Placement Drive Tracker <your-address@gmail.com>
   ```

   Create an App Password in your Google Account's Security settings after enabling 2-Step Verification. Use the App Password, not your normal Google password. Never commit `.env` or share your App Password.

   The worker retries failed sends three times.
3. Start the services:

   ```sh
   export PATH="$HOME/.docker/bin:$PATH"  # Docker Desktop CLI, if `docker` is not on PATH
   docker compose up --build
   ```

4. Open [http://localhost:8000](http://localhost:8000). The API reference is at [http://localhost:8000/docs](http://localhost:8000/docs).

Compose starts PostgreSQL, Redis, the local Mailpit inbox, the API, and the reminder worker; it applies the database migration (including three fictional sample drives). Clicking **Remind me** queues a confirmation email immediately and a follow-up reminder for 9:00 AM UTC on the day before the drive deadline. With the default Mailpit settings, inspect locally captured emails at [http://localhost:8025](http://localhost:8025); with Gmail configured, emails are sent to the address on the student's account.

Open [http://localhost:8000](http://localhost:8000), choose **Create account**, and enter a name, college email, graduation batch, CGPA, and password. For a quick walkthrough, use batch `2027` and CGPA `7.0`; the sample drives will show both eligible and ineligible matches. Use the sun/moon button to switch between light and dark themes.

To stop the services, run `docker compose down`. To stop and remove the local database volume as well, run `docker compose down -v` (this permanently deletes local database data).

## Deploy a free demo on Render

The included `render.yaml` Blueprint deploys the Dockerized app and a managed PostgreSQL database. To deploy:

1. Sign in to [Render](https://dashboard.render.com/) and connect your GitHub account.
2. Select **New > Blueprint**, choose `AbhishekJoshi24/placement-drive-tracker` and the `main` branch.
3. Review the two free resources (web service and PostgreSQL database), then apply the Blueprint.
4. Open the `onrender.com` URL shown for the web service after its first deploy completes.

This is a demo configuration, not production hosting. The free web service sleeps after inactivity; its first request can take **20–40 seconds** while it wakes. Free PostgreSQL is limited to 1 GB and expires after 30 days. This demo disables Redis and email reminders: free Render services cannot send SMTP traffic on port 587, and reminder jobs need a continuously running worker. Use the Docker Compose setup or upgrade to paid persistent services to enable reminders.

To enable a placement-cell admin, set `ADMIN_EMAILS` in the Render service environment to the comma-separated email addresses of existing accounts.

## Analytics and placement admin

- Students can review response rate, stage funnel, and average entered CTC in their dashboard. CTC values are optional and stored in LPA.
- Add the email of an existing account you control to Render's `ADMIN_EMAILS` environment variable to grant it admin access. Create the account before adding its email; new signups cannot claim an allowlisted address. Admins can post, close, and reopen placement drives; new-drive alerts are stored for signed-in accounts and appear in their dashboard. Do not configure this value with a student-controlled email address.
- Signed-in users can change their login email or password from **Edit profile → Change login details** after confirming their current password. Admin email changes only work when the new email is already in Render's `ADMIN_EMAILS` allowlist.

## Chrome extension

The extension is an optional Chrome demo for saving jobs to the signed-in Trackr account.

1. In Chrome, open `chrome://extensions` and enable **Developer mode**.
2. Choose **Load unpacked** and select this repository's `extension/` folder.
3. Open the **Trackr Job Saver** popup and sign in with the same account used on the website. After updating extension files, click **Reload** on `chrome://extensions` and refresh any open job tabs.
4. Before saving, choose **Applied via**: LinkedIn, Naukri, Indeed, Wellfound, Company website, Referral, Campus placement, or **Custom**. For Custom, enter the source name. The chosen value is saved and shown on the application card.
5. On LinkedIn, a successful **Easy Apply** confirmation is automatically tracked while the extension is signed in. The website dashboard refreshes its application list while open; the LinkedIn status and separate section show the imported job.

The extension does not read LinkedIn credentials or submit applications. Auto-tracking depends on LinkedIn showing a successful Easy Apply confirmation, and LinkedIn may change its page UI. If a job was already applied to or the confirmation wasn't detected, open its listing and save it from the popup instead. **Read current job page** autofill supports LinkedIn and Wellfound; for other job boards, enter the company and role in the popup form and choose the matching **Applied via** value.

The extension currently connects to `https://placement-drive-tracker.onrender.com`; update the API origin in `extension/background.js` and the app host permission in `extension/manifest.json` if the service uses a different domain.

## Run a local preview without Docker

For UI and API development on a machine without Docker, use the bundled SQLite preview mode. It persists data in `placement.db`, bypasses Redis caching, and disables reminder scheduling; PostgreSQL, Redis caching, and email reminders are available through Docker Compose.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export DATABASE_URL=sqlite:///./placement.db
export REDIS_ENABLED=false
export JWT_SECRET=local-preview-secret-change-before-deploy
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

Open [http://localhost:8000](http://localhost:8000); the migration seeds the same sample drives.

## Eligibility rules

- A student's CGPA must meet or exceed the drive's minimum.
- If a drive lists eligible batches, the student's batch must be included.
- An empty batch list means the drive is open to all batches.
- The dashboard includes all active drives, including past deadlines, and labels expired deadlines as closed.

## API overview

- `POST /api/auth/register`, `POST /api/auth/login` — create an account or obtain a bearer token.
- `GET /api/me`, `PATCH /api/me` — view or update the authenticated student's profile; `PATCH /api/me/credentials` changes login details after verifying the current password.
- `GET /api/me/login-history` — view the latest 25 successful sign-ins for the authenticated account. Login history stores timestamps only, never passwords.
- `GET /api/applications`, `POST /api/applications`, `PATCH /api/applications/{application_id}` — list, add, and update the signed-in student's private company application tracker, including the optional `applied_via` source label.
- `GET /api/analytics` — view the signed-in student's application totals, response rate, stage funnel, and entered CTC average.
- `GET /api/notifications`, `PATCH /api/notifications/{notification_id}/read` — list and mark the signed-in user's placement-drive alerts as read.
- `GET /api/admin/analytics`, `GET/POST /api/admin/drives`, `PATCH /api/admin/drives/{drive_id}` — admin-only placement-cell analytics and drive management, gated by `ADMIN_EMAILS`.
- `POST /api/chat`, `POST /api/chat/actions` — ask the assistant about current placement drives and propose add, edit, or delete actions; tracker changes require explicit confirmation.
- `GET /api/drives` — list active drives with profile-specific eligibility and deadline details.
- `POST /api/drives/{drive_id}/reminders` — queue an immediate schedule-confirmation email and a follow-up reminder for the day before the deadline.
- `GET /api/health` — check PostgreSQL and Redis connectivity.

Eligibility results are cached in Redis for 60 seconds per batch/CGPA profile. Passwords are Argon2-hashed; API access tokens expire after the configured `ACCESS_TOKEN_MINUTES`.

## Tests

```sh
python -m unittest discover -s tests
node --test tests/extension.test.cjs
```

## Configuration

Docker Compose reads settings from `.env`. Start with `.env.example`; keep real credentials in the ignored `.env` file. Important settings:

| Variable | Purpose |
| --- | --- |
| `JWT_SECRET` | Secret used to sign access tokens; use a random value of at least 32 characters. Direct local runs generate a temporary process-local secret if unset. |
| `POSTGRES_PASSWORD` | Local PostgreSQL password used by Compose. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS` | Email server and transport settings. |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Optional SMTP login; use a provider-specific app password where required. |
| `MAIL_FROM` | Sender name and address displayed in email. |
| `GEMINI_API_KEY` | Server-side Google Gemini key required for the assistant. Configure it as a secret in Render; never commit it. |
| `GEMINI_MODEL` | Gemini model name; defaults to `gemini-3.5-flash-lite`. |
| `ADMIN_EMAILS` | Comma-separated existing account emails allowed to use the placement admin dashboard. |

The assistant answers from the app's current placement-drive list and the signed-in user's tracker; it does not search external job boards. Chat messages and the minimum relevant drive/tracker context are sent to Google Gemini to produce a response. Passwords, account emails, and profile identifiers are not sent; chat transcripts are not stored. Tracker changes are only saved after the user confirms them in the chat.

## Production notes

Use unique random secrets and strong database credentials, configure a trusted SMTP provider, and restrict service ports before deployment. The included secrets are example values for a local development setup only. The sample drive records are fictional and should be replaced with verified campus placement data.
