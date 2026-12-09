# Admissions Connect

A real Frappe CRM extension with a dedicated admissions workspace and simulated WhatsApp, SMS and voice. Native CRM Lead and CRM Call Log remain the source of truth. No real communication provider is connected.

## Local development on Windows

Start Docker Desktop, then from this directory:

```powershell
./scripts/setup-local.ps1
docker compose logs -f app
```

Open **http://localhost:8000/admissions** when installation finishes. Credentials are generated in `.runtime/credentials.txt` (ignored by Git). The manager and counsellor sign in with separate Frappe accounts. The development server binds only to localhost.

```powershell
docker compose stop
docker compose up -d
docker compose exec app bench --site admissions.localhost migrate
docker compose exec app bash /workspace/scripts/test-site.sh
python -m unittest discover -s tests -v
```

The workspace uses [Frappe UI](https://ui.frappe.io/) 1.3.0 with its Tailwind preset and bundled Inter font. Compose builds the frontend if assets are missing. To rebuild after editing Vue files, run `npm --prefix frontend ci` and `npm --prefix frontend run build` from the project folder.

Database and sites persist in Docker volumes. Do not run `docker compose down -v` unless intentionally deleting the local site and all its records.

## Install on an existing Bench

Local verification used Frappe 15.126.0 and CRM 1.92.0. From a compatible bench with CRM installed, register the app, build its frontend assets, then install it on the site:

```sh
bench get-app /path/to/admissions-crm
npm --prefix apps/university_communications/frontend ci
npm --prefix apps/university_communications/frontend run build
bench --site your-site install-app university_communications
bench --site your-site migrate
```

Grant counsellors both `Admissions Counsellor` and native CRM `Sales User`; managers need `Admissions Manager` and `Sales Manager`. The initial policy restricts counsellors to `CRM Lead.lead_owner`. Configure the site timezone as Asia/Kolkata. Demo people are not installed automatically by app installation; the local Docker entrypoint explicitly enables and seeds them.

See `docs/ARCHITECTURE.md`, `docs/VERIFICATION.md` and the implementation plan for coverage and remaining production work.
