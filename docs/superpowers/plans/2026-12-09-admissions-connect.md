# Admissions Connect implementation plan

**Goal:** Deliver a running local Frappe CRM with a polished admissions workspace and safe simulated communications.
**Architecture:** Native CRM records plus a separate Frappe extension. Authenticated Python commands use MariaDB records and Redis workers. A custom web workspace uses those same records.
**Spec:** `docs/superpowers/specs/2026-12-09-admissions-connect-design.md`
**Global constraints:** Dummy-only adapters. No real outbound API calls. No duplicate applicant database. Work in the requested directory. Preserve server authorization and CSRF protection.

## Review focus

Unassigned lead and related-record access; replay with conflicting payload; revocation between queue and dispatch; crashes with uncertain acceptance; stale campaign approval and duplicate audience.

## Tasks

- [x] Runtime and schema: package/hooks, native custom fields, UC DocTypes, reproducible Docker development environment, opt-in seed.
- [x] Communication domain: unit tests for validation, template rendering, SMS units and status transitions; adapter boundary, command idempotency, policy and transactional dispatcher.
- [x] Application APIs: lead/task operations, permissions, timeline, simulated events/calls and campaign controls; Frappe integration tests.
- [x] Workspace: official Frappe UI sidebar, filters, detail views and dialogs, plus campaign and provider screens.
- [x] Verification: real installation and repeat migration, focused unit/integration suite, browser workflows and local final review. Exact versions and startup steps are recorded. The independent reviewer could not run because of workspace credits.
