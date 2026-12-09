# Admissions Connect implementation plan

**Goal:** Deliver a running local Frappe CRM with a polished admissions workspace and safe simulated communications.
**Architecture:** Native CRM records plus a separate Frappe extension. Authenticated Python commands use MariaDB records and Redis workers. A custom web workspace uses those same records.
**Spec:** `docs/superpowers/specs/2026-12-09-admissions-connect-design.md`
**Global constraints:** Dummy-only adapters. No real outbound API calls. No duplicate applicant database. Work in the requested directory. Preserve server authorization and CSRF protection.

## Review focus

Unassigned lead and related-record access; replay with conflicting payload; revocation between queue and dispatch; crashes with uncertain acceptance; stale campaign approval and duplicate audience.

## Tasks

- [ ] Runtime and schema: package/hooks, native custom fields, UC DocTypes, reproducible Docker development environment, opt-in seed.
- [ ] Communication domain: unit tests for validation, template rendering, SMS units and status transitions; adapter boundary, command idempotency, policy and transactional dispatcher.
- [ ] Application APIs: lead/task operations, permissions, timeline, simulated events/calls and campaign controls; Frappe integration tests.
- [ ] Workspace: responsive sidebar/table/detail views, compose and call dialogs, campaign and provider screens, loading/errors/empty states.
- [ ] Verification: real installation and repeat migration, focused unit/integration suite, browser workflows and independent final review. Record exact versions and startup instructions.
