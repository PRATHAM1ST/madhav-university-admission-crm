# Day 1 · Admissions communication workspace

## Implementation checklist

- [x] Audit the installed stack, existing data flow, permissions and tests.
- [ ] Add provider contracts and verify the mock-only boundary.
- [ ] Add a per-user Dockview workspace and narrow-screen tabs.
- [ ] Build independent WhatsApp, Exotel voice and SMS experiences.
- [ ] Place recipient verification and consent history in each channel.
- [ ] Add a unified, deterministic applicant activity timeline.
- [ ] Verify the mounted Docker site, frontend, provider fixtures and browser workflows.

## Baseline

The local Docker site uses Frappe Framework **15.126.0**, Frappe CRM **1.92.0** (commit `638bf3db23e7142870819a213368e028866b79b1`), and Admissions Connect **0.1.0**. No WhatsApp app is installed. The work started with a clean `main` at `47f3ea3`. The active Docker service mounts this checkout, so the Day 1 branch uses the same checkout and development volumes. The test script uses `test-admissions.localhost`.

The existing site responded on port 8000. The baseline frontend compiled with Node 24.15.0 and npm 11.12.1. The 10 host Python tests and 25 site integration tests passed. Vite reported its existing large-chunk warning.

## Native capability mapping

| Area | Available on the pinned stack | Day 1 decision |
| --- | --- | --- |
| Admissions records | CRM Lead, CRM Deal, Contact and CRM Organization | Keep CRM Lead and its admissions custom fields as the applicant record. Keep native contact and deal workflows accessible in CRM. Admissions stages and assignments remain on the existing lead. |
| Voice records | CRM Call Log, CRM Exotel Settings, CRM Telephony Agent, CRM Telephony Phone and the native Exotel modal | Reuse CRM Call Log and the agent device lookup. The native Exotel handler makes requests directly, independently creates call logs and links by phone number. Use its Voice v1 contract with an admissions outbox adapter and the verified applicant link. |
| WhatsApp | CRM activities/composables and methods in `crm.api.whatsapp`, gated on WhatsApp Settings and an active WhatsApp Account | The pinned CRM expects the separate `frappe_whatsapp` app and its WhatsApp Message records. Its document controller submits outbound requests on update. Use a Meta-compatible mock with the existing message intents and inbound event records. An optional native migration needs a pinned add-on and a proven way to preserve policy on all outbound paths. |
| SMS | Framework SMS Settings with a generic gateway abstraction | Keep channel-specific consent, approved revisions and DLT mapping. Use the documented Exotel SMS v1 adapter. |
| Activities | Native Comment, ToDo, CRM activity and notification APIs | Reuse Comment and ToDo. Combine those records with admissions consent, audit, campaign and communication records for the applicant timeline. |
| Assignment | CRM assignment settings, framework assignment rules and document permissions | Keep the existing admissions-specific owner and confirmed distribution logic, including reassignment audit and follow-up transfer. |
| Views | Native CRM View Settings and list filters | Keep the existing CRM list views. Dock layout preferences belong to the current user and contain only workspace geometry and static panel IDs. |
| Realtime and async | Socket.IO, `publish_realtime`, workers and scheduler | Keep the Frappe queue and scheduler recovery. The workspace can refresh authenticated call and delivery state from the same records. |
| Reliability | Frappe transactions, role permissions and document hooks | Keep UC Endpoint, Consent Event, Suppression, Outbox, Dispatch Attempt and Provider Event as the policy and dispatch records. Keep UC Recording Asset as private recording metadata and UC Campaign/Recipient as campaign controls. |

## References

- [Frappe CRM Exotel integration](https://docs.frappe.io/crm/exotel) and [pinned Exotel handler](https://github.com/frappe/crm/blob/638bf3db23e7142870819a213368e028866b79b1/crm/integrations/exotel/handler.py)
- [Frappe CRM WhatsApp integration](https://docs.frappe.io/crm/whatsapp), [pinned CRM WhatsApp API](https://github.com/frappe/crm/blob/638bf3db23e7142870819a213368e028866b79b1/crm/api/whatsapp.py) and [Frappe WhatsApp document controller](https://github.com/shridarpatil/frappe_whatsapp/blob/master/frappe_whatsapp/frappe_whatsapp/doctype/whatsapp_message/whatsapp_message.py)
- [Exotel Voice v1](https://developer.exotel.com/docs/voice-v1/api-reference/connect-two-numbers), [Exotel SMS](https://developer.exotel.com/docs/sms-api/api-reference/send-sms), [Meta Cloud API](https://developers.facebook.com/documentation/business-messaging/whatsapp/about-the-platform/) and [Dockview](https://dockview.dev/)
