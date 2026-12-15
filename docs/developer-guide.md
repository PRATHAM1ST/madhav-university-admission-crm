# Admissions Connect developer guide

The admissions workspace lives at `/admissions`. Frappe provides authentication, permissions and Python RPCs. Frappe CRM owns enquiry, call, comment and follow-up records. Vue and Frappe UI render the admissions workspace. MariaDB stores records and deferred communication requests. Redis delivers jobs and realtime invalidations.

## Start and verify the simulator

Use the operating-system-specific setup in the [README](../README.md). The Compose site runs on localhost with fictional demo accounts and the dummy communication provider. Use the separate integration-test site for fixtures that commit data or change policy.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
python -m unittest discover -s tests -v
docker compose exec app bash /workspace/scripts/test-site.sh
python scripts/generate_openapi.py --check
```

To check the complete browser workflow with an installed browser, set `UC_E2E_BROWSER_CHANNEL` to its Playwright channel and run `npm --prefix frontend run test:founder`. The test reads the local demo password from environment variables or the ignored `.env`.

## Find a change's entry point

| Responsibility | Familiar equivalent | Project source |
| --- | --- | --- |
| Session, routes and RPC requests | Laravel session and controllers or Django views and middleware | `frontend/src/api.js`, `university_communications/api.py`, `permissions.py` |
| Schema and migrations | Laravel or Django models and migration commands | `university_communications/university_communications/doctype`, `install.py`, `patches.txt` |
| Contact eligibility and durable messaging | Service layer with a persisted job record | `consent.py`, `policy.py`, `api.py`, `dispatch.py`, `events.py` |
| Admissions call simulation | Transactional routing and provider adapter | `calls.py`, `providers.py`, `exotel.py`, `frontend/src/CallCenter.vue` |
| User interface | Client bundle mounted in the website template | `frontend/src/App.vue`, `router.js`, `university_communications/www/admissions.html` |

## Trace a WhatsApp template

1. The composer in `WhatsAppPanel.vue` displays the current recipient, permission snapshot and template choices. It sends the selected endpoint and request key through `frontend/src/api.js`.
2. `api.send_message` checks lead write access and queues a request only after the current endpoint, consent, suppression, provider and selected template pass policy. The unique request key prevents duplicate queue entries.
3. `dispatch.dispatch_intent` rechecks policy and the frozen template revision. It commits the dispatch attempt before calling the simulator adapter.
4. `events.apply_receipt` updates the request as the simulator reports a new state. Realtime invalidation or the next recovery read refreshes the thread.

In browser developer tools, inspect the JSON RPC response and its `message` envelope. For queued requests, use **Integration diagnostics** and correlate the request ID with its dispatch attempt and provider events. Local worker and scheduler logs are `logs/uc-worker.log` and `logs/uc-scheduler.log` in the Compose app container. Keep applicant details out of shared logs and examples.

## Operate the call simulator

Use **Integration diagnostics → Demo scenarios** to create an incoming call for an enquiry or a fictional unknown caller. An available assigned counsellor receives a matched call. A busy or unavailable owner keeps the caller in their queue. Unknown and shared callers use the available counsellor pool. The oldest waiting calls are considered first and unlinked queue rows expose routing and elapsed time. Answer, decline, end and disposition are available in the Call Center and call details. The assigned agent can confirm the caller's identity and link an eligible enquiry from call details. Drafts save to the call log with a revision check for concurrent edits.

Waiting and offer deadlines default to 120 and 30 seconds. The local site can override them through `uc_sim_call_wait_seconds` and `uc_sim_call_offer_seconds`. The minute scheduler sweeps expired calls and the short worker advances the queue after terminal receipts and explicit call actions. The manager can simulate abandonment of a waiting caller. An unlinked callback disposition stores the requested time on the call log. Native ToDo creation requires an enquiry.

After updating the workspace code, run the normal site migration and restart the application to register scheduler hooks and add the call fields. Existing call records retain their history. An earlier application revision can ignore the added fields after active simulated calls are resolved. Actual Exotel traffic requires separate provider qualification and configuration. [Provider integration plan](EXOTEL-INTEGRATION.md)

## Maintain the API reference

The authenticated **Developer reference** discovers the app's whitelisted Python functions on each request. The frontend build regenerates the checked-in [OpenAPI file](api/openapi.json) from the same source. Run `npm --prefix frontend run watch:api` to regenerate the file while editing Python, or `python scripts/generate_openapi.py --check` to verify it. API docstrings supply descriptions, signatures supply parameters, and type annotations supply schemas where available. Unannotated responses have an unspecified schema. The [workspace RPC catalogue](API.md) describes business rules and role boundaries.

Open an operation and select **Try this endpoint** to enter query parameters or a JSON request body. The playground sends the request to the current site using your Frappe session and shows the HTTP status, elapsed time, headers, and response body. You can copy the URL or JSON response and download file responses. Requests run against the site's current data and permissions.

The playground preloads a request example. Read requests that take a lead suggest records available to your session. Other example IDs are fictional. Fields with documented choices use a dropdown, and JSON responses are indented and syntax highlighted. **Use example** restores the sample and **Clear inputs** starts an empty request. The reference shows each field's type, requirement, description, and example. Python signatures determine the required fields. For conditional fields, the description explains when to supply them.

Shared parameter names get their descriptions and examples from `api_parameter_docs.py`. For an endpoint-specific override, add one-line docstring directives beside the Python function. Use `:param field:` for the description, `:example field:` for a JSON value, `:type field:` for an explicit JSON Schema type, and `:choices field:` for a JSON array of choices. Use `:option field:` to document a named keyword option accepted through `**kwargs`. An optional `:sample:` JSON object selects values to preload in the request.

## Use the command palette

Open **Search** in the sidebar or press **Ctrl+K** or **⌘K**. The empty palette offers recent leads, upcoming work, create commands, navigation, settings and actions for the current page. Use the arrow keys to move, **Enter** to select, and **Esc** to close. **Backspace** in an empty sub-menu returns to the main palette.

Records can match titles, IDs, programme names, email addresses or phone numbers where those fields apply. Activity searches comments, CRM notes, email and WhatsApp or SMS content on accessible records. An Admissions lead activity result opens the matching entry. Native record commands open the installed Frappe form. Use **See all results** to browse by category.

The search inventory is explicit in `university_communications/search.py`. Use native Frappe read and create permissions for CRM records and the parent record's visibility for activity. Personal note searches are scoped to the signed-in owner and campaign results require an admissions manager. [Frappe CRM command palette](https://docs.frappe.io/crm/command-palette)
