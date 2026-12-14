# Day 3 · Founder demo hardening

## Prioritized implementation checklist

- [x] Review the Day 1 and Day 2 handovers and commits, the installed dependency versions, the recipient-evidence migration, and the working tree.
- [x] Start from the existing local Compose site and establish the Python, Frappe, and production-build baseline.
- [ ] Harden simulation isolation and scoped communication access before adding controls.
- [ ] Add manager diagnostics to the existing provider workspace, using Frappe UI components and theme.
- [ ] Check database and frontend query costs against the existing paths before changing them.
- [ ] Seed and document a repeatable fictional founder workflow.
- [ ] Verify the application against real HTTP responses and record the final results, limitations, and commit history.

The branch was clean at `6b258ae`. The local stack is Frappe 15.126.0, CRM 1.92.0, optional Frappe WhatsApp 1.0.12, Frappe UI 1.3.0, Dockview 5.2.0, and Socket.IO Client 4.8.3. The baseline passed 14 host tests and 64 site tests. The frontend build passed with Vite's existing large-chunk warning. The site test produced CSS parser diagnostics from a native asset and exited successfully.
