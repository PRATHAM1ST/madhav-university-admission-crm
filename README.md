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
| [Admissions Connect · manager](http://localhost:8000/admissions) | `manager@example.test` | Demo user password |
| [Frappe Desk · site administration](http://localhost:8000/app) | `Administrator` | Administrator password |
| [Native Frappe CRM](http://localhost:8000/crm) | Any of the accounts above | Its corresponding password |

For Windows script setup, find both passwords in **`.runtime/credentials.txt`**. For manual setup, use `UC_DEMO_PASSWORD` and `ADMIN_PASSWORD` from `.env`. Sign out before switching roles, or use a separate browser profile.

Open a fictional lead such as **Aanya Mehta** to try a WhatsApp or SMS template, simulate a call and save a follow-up. To try a campaign, sign in as the manager and preview the seeded campaign. Campaigns require a different manager from the author to approve them.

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
```

See [architecture](docs/ARCHITECTURE.md) for the consent, outbox and campaign model and [verification](docs/VERIFICATION.md) for the checks performed on the pinned stack.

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

Assign both roles for each account in Frappe Desk:

| Account | Roles |
| --- | --- |
| Counsellor | `Admissions Counsellor` and `Sales User` |
| Manager | `Admissions Manager` and `Sales Manager` |

Counsellors see leads assigned to them through `CRM Lead.lead_owner`. An existing Bench install creates dummy provider and template configuration. Fictional people and demo login accounts are seeded only by the local Docker setup.

Live provider adapters, webhook verification, recording storage and actual billing are future integration work.
