# Admissions Connect

A real Frappe CRM extension with a dedicated admissions workspace and simulated WhatsApp, SMS and voice. Native CRM Lead and CRM Call Log remain the source of truth. No real communication provider is connected.

## Local development on Windows

Start Docker Desktop, then from this directory:

```powershell
./scripts/setup-local.ps1
docker compose logs -f app
```

Open **http://localhost:8000/admissions** when installation finishes. Credentials are generated in `.runtime/credentials.txt` (ignored by Git). The manager and counsellor are separate real Frappe users, not a browser role toggle. This local development setup binds only to localhost; it is not a production deployment.

```powershell
docker compose stop
docker compose up -d
docker compose exec app bench --site admissions.localhost migrate
docker compose exec app bench --site admissions.localhost run-tests --app university_communications
python -m unittest discover -s tests -v
```

Database and sites persist in Docker volumes. Do not run `docker compose down -v` unless intentionally deleting the local site and all its records.

## Install on an existing Bench

Use compatible Frappe 15/16 and CRM 1.x. Pin and test exact versions for your environment. From the bench, with this repository available:

```sh
bench get-app /path/to/admissions-crm
bench --site your-site install-app university_communications
bench --site your-site migrate
```

Grant counsellors both `Admissions Counsellor` and native CRM `Sales User`; managers need `Admissions Manager` and `Sales Manager`. The initial policy restricts counsellors to `CRM Lead.lead_owner`. Configure the site timezone as Asia/Kolkata. Demo people are not installed automatically by app installation; the local Docker entrypoint explicitly enables and seeds them.

See `docs/ARCHITECTURE.md`, `docs/VERIFICATION.md` and the implementation plan for coverage and remaining production work.
