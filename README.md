# Admissions Connect

Admissions Connect is a Frappe CRM app for university admissions teams. It uses native CRM leads and call logs, with a dedicated workspace built with [Frappe UI](https://ui.frappe.io/). Counsellors manage enquiries, conversations and follow-ups. Managers can reassign leads, approve campaigns and review provider status.

WhatsApp, SMS and voice run in simulation mode. The demo uses fictional records and does not require provider accounts or API keys.

## Quick start with Docker

You need Git and a running Docker installation with Docker Compose v2. On Windows or macOS, start Docker Desktop first. The first startup downloads images and builds the Frappe CRM and Admissions Connect frontends, so it can take several minutes. Node and Python on the host are optional.

Clone the repository and open the project directory:

```sh
git clone https://github.com/PRATHAM1ST/madhav-university-admission-crm.git
cd madhav-university-admission-crm
```

**Windows (PowerShell)**

```powershell
./scripts/setup-local.ps1
docker compose logs -f app
```

The setup script generates passwords and writes them to `.runtime/credentials.txt`. If your PowerShell execution policy blocks the local script, run it in a new PowerShell process with `powershell -NoProfile -ExecutionPolicy Bypass -File ./scripts/setup-local.ps1`.

**macOS or Linux**

```sh
cp .env.example .env
```

Open `.env` and set distinct passwords for `DB_ROOT_PASSWORD`, `ADMIN_PASSWORD` and `UC_DEMO_PASSWORD`. Then start the stack:

```sh
docker compose up -d
docker compose logs -f app
```

Wait for the app log to show `Running on` port 8000. Pressing Ctrl+C exits log viewing while Docker keeps the app running. The container installs Frappe CRM 1.92.0 and Admissions Connect on Frappe 15.126.0.

## Sign in

| Workspace | Username | Password |
| --- | --- | --- |
| [Admissions Connect · counsellor](http://localhost:8000/admissions) | `counsellor@example.test` | Demo user password |
| [Admissions Connect · second counsellor](http://localhost:8000/admissions) | `counsellor.two@example.test` | Demo user password |
| [Admissions Connect · manager](http://localhost:8000/admissions) | `manager@example.test` | Demo user password |
| [Admissions Connect · independent campaign approver](http://localhost:8000/admissions) | `manager.two@example.test` | Demo user password |
| [Frappe Desk · site administration](http://localhost:8000/app) | `Administrator` | Administrator password |
| [Native Frappe CRM](http://localhost:8000/crm) | Any of the accounts above | Its corresponding password |

For Windows script setup, find both passwords in **`.runtime/credentials.txt`**. For manual setup, use `UC_DEMO_PASSWORD` and `ADMIN_PASSWORD` from `.env`. Sign out before switching roles, or use a separate browser profile.

Open a fictional lead such as **Aanya Mehta** to try a WhatsApp or SMS template, simulate a call, save a call summary and schedule a callback. Review outcomes and synthetic playback under **Calls & recordings**. Managers can select enquiries from **All leads** or **Intake queue**, then preview and confirm distribution. Managers can also simulate inbound routing and preview the seeded campaign. Campaigns require a different manager from the author to approve them.

Managers can use **Team performance** to compare counsellors, drill into work over a selected date range, and record feedback, recognition, or flags. **My performance** shows each counsellor their own metrics and shared reviews. The reports count activity recorded in the CRM, including simulations. Stage transitions, structured handoffs and attributed follow-up completion accumulate from the performance upgrade onward.

Open **Reference library** to search programme details, FAQs, guides, brochures and shared talking points. Managers maintain programme entries and decide which resources to publish and share. Counsellors can save private, reusable notes in **My notes**. The reference panel starts at the applicant’s matching programme in the call workspace and under **Find resources** on a lead. Use the programme selector to browse alternatives and **Set as lead interest** to save the applicant’s choice.

For published shareable resources, preview the exact WhatsApp text and link before sending a simulation. A closed reply window offers an approved template to invite a reply. Brochures and other documents are shared as links. Seeded reference examples are fictional.

## Run and update the local app

| Task | Command |
| --- | --- |
| Check containers | `docker compose ps` |
| Follow app logs | `docker compose logs -f app` |
| Stop for the day | `docker compose stop` |
| Start again | `docker compose up -d` |
| Load updated Python code and apply migrations | `docker compose restart app` |
| Check installed app versions | `docker compose exec app bench version` |

Compose stores the database and site in named volumes. `docker compose stop` preserves them. `docker compose down -v` permanently deletes the local database and site volumes.

If port 8000 is already in use, add `UC_HTTP_PORT=8001` to `.env`, run `docker compose up -d` again and use port 8001 in your browser. The development site listens on localhost only. If setup stops before the server starts, inspect `docker compose logs --tail=100 app`, fix the reported error and run `docker compose up -d` again. Changing the password variables after site creation does not reset existing accounts.

## Develop and test

Docker builds the workspace on first startup. For frontend edits on the host, install Node.js 22.12+ with npm and rebuild from the repository root:

```sh
npm --prefix frontend ci
npm --prefix frontend run build
```

The compiled assets go to `university_communications/public/admissions/` and are ignored by Git. Reload the workspace after a build. The frontend source lives in `frontend/src/`. Python APIs, DocTypes and the dummy providers live in `university_communications/`.

```sh
# Pure Python rule tests (Python 3.10+).
python -m unittest discover -s tests -v

# Frappe integration tests on their own local test site.
docker compose exec app bash /workspace/scripts/test-site.sh

# Browser workflow against the running local demo.
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:founder
```

For an installed Chrome or Edge, set `UC_E2E_BROWSER_CHANNEL` to `chrome` or `msedge`. The browser test uses the demo password from the local environment or `.env`. It leaves a uniquely named fictional QA enquiry, follow-up, communications and campaign for inspection. Run it while the demo counsellor account has no active call.

Environment variables are listed in [the example environment file](.env.example). The app uses a short queue worker and the Frappe scheduler. Open **Integration diagnostics** as a manager to inspect queue state, recent worker activity and provider callbacks. If the status says **Awaiting sweep**, check `docker compose exec app tail -n 50 logs/uc-scheduler.log` and `logs/uc-worker.log` inside the container. Changes to DocTypes and indexes are applied by `bench migrate`, which runs on Compose app startup.

See the [founder walkthrough](docs/implementation/FOUNDER-DEMO.md) for the demo sequence and scoped restore, [architecture](docs/ARCHITECTURE.md) for the data and provider model, and the [developer guide](docs/developer-guide.md) for source navigation, tests, call simulator operation and the API contract.

## Install on an existing Frappe Bench

Use a development or staging site with Frappe and CRM installed. The verified versions are Frappe 15.126.0 and CRM 1.92.0. From the Bench directory, with Node.js and npm available:

```sh
bench get-app --skip-assets university_communications https://github.com/PRATHAM1ST/madhav-university-admission-crm.git
npm --prefix apps/university_communications/frontend ci
npm --prefix apps/university_communications/frontend run build
bench build --app university_communications
bench --site your-site install-app university_communications
bench --site your-site migrate
bench --site your-site enable-scheduler
```

Run a queue worker that consumes the `short` queue and keep the Bench scheduler running. For local development, `bench start` starts these processes. Set the site timezone to **Asia/Kolkata**.

Enable simulated communications explicitly on a fictional development site with `bench --site your-site set-config uc_demo_enabled 1 --parse`. The Compose launcher configures this for `admissions.localhost` automatically.

Assign both roles for each account in Frappe Desk:

| Account | Roles |
| --- | --- |
| Counsellor | `Admissions Counsellor` and `Sales User` |
| Manager | `Admissions Manager` and `Sales Manager` |

Counsellors see leads assigned to them through `CRM Lead.lead_owner`. An existing Bench install creates dummy provider and template configuration. Fictional people and demo login accounts are seeded only by the local Docker setup.

See the [Exotel integration plan](docs/EXOTEL-INTEGRATION.md) for the simulated contracts and live rollout.

### Native Frappe provider tools

Set `UC_INSTALL_FRAPPE_WHATSAPP=1` in the local Docker `.env` and run `docker compose up -d` to install the pinned [Frappe WhatsApp](https://github.com/shridarpatil/frappe_whatsapp) app. In an existing running demo container, run `docker compose exec app bash /workspace/scripts/install-frappe-whatsapp.sh admissions.localhost` followed by `docker compose restart app`. Users with access to the native WhatsApp Templates DocType can open **Templates → Browse Frappe templates** on a lead to see approved upstream templates and open their Frappe Desk forms. On demo sites, native WhatsApp operations that need a provider token are disabled.

The Calling tab includes permitted links to the native [Frappe CRM Exotel](https://docs.frappe.io/crm/exotel) settings and telephony agents. Frappe Exotel call logs already linked to the lead appear there and open in Desk. The archived `exotel_integration` app requires ERPNext. The local Docker workspace keeps sends and calls in simulation mode.
