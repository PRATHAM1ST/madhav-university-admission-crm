# Founder demonstration

## Start and sign in

From the repository root, start Docker Desktop and run `docker compose up -d`. On a fresh Windows checkout, run `./scripts/setup-local.ps1` first. Wait for the app to report that port 8000 is listening, then open [Admissions Connect](http://localhost:8000/admissions). Use separate browser profiles for the manager, counsellor and reviewer so each keeps its own Frappe session.

| Role | Login | Use during the demonstration |
| --- | --- | --- |
| Admissions manager | `manager@example.test` | Management dashboard, assignment, campaign preparation and provider scenarios |
| Counsellor A | `counsellor@example.test` | Tara's enquiry, communications and follow-up |
| Counsellor B | `counsellor.two@example.test` | Ojas's completed, failed and unresolved communication history |
| Second admissions manager | `manager.two@example.test` | Independent approval and delivery report |

Use the local demo password in `UC_DEMO_PASSWORD` or the Windows setup file `.runtime/credentials.txt`. The **Demo mode** badge indicates the enabled fictional environment. All providers run as in-process fixtures.

## Walkthrough

1. As the first manager, open **Management dashboard** and review **Admissions conversion funnel**. Drill into **New enquiries** or **Unassigned leads**. Open **Leads**, choose the **Unassigned leads** view and find **Tara Joshi**, a new Computer Science enquiry with a parent contact. Assign Tara to Counsellor A. The lead's **Reassign** action and the reviewed distribution dialog use the same native owner field.
2. In Counsellor A's session, open Tara from Leads or the assignment notification. Open **More applicant details** to show the parent fields. From **Communications → Layout**, choose **Side by side** and drag a divider. Reload or open another enquiry and return to show the saved arrangement.
3. In **WhatsApp**, open **Templates**, choose **Campus visit invitation**, use the template and select **Queue WhatsApp**. Show the delivery state. Copy the lead identifier from the URL after `#/lead/`.
4. As the manager, open **Integration diagnostics → Demo scenarios**. Enter Tara's enquiry ID, select **WhatsApp applicant reply** and send a request for the brochure. Return to Counsellor A. Open **Reference library → Computer Science sample brochure → Prepare WhatsApp**, then share it. The reply opens the window for free-form content.
5. In Tara's **Calling** panel, select **Call → Start call**. Open the programme reference while the call is connected. Minimize the console, navigate to another page and reopen **Active call** from the top bar. End the call, add notes and a disposition, and update the stage to **Interested**. Choose **Callback requested** with a future follow-up time, or use **Follow-ups → Schedule** after saving the summary.
6. In **SMS**, choose **Counselling follow-up**, review the recipient and SMS preview, and queue the reminder. Open Tara's **Activity** to review the ordered communication, stage and follow-up events. Open **Vihaan Desai** as Counsellor A to show the existing WhatsApp opt-out and disabled send. As Counsellor B, open **Ojas Das** to show the populated histories, including delivered, failed and unknown requests.
7. As the first manager, open **Campaigns → New campaign**. Choose SMS and **Counselling follow-up**, and filter by B.Tech Computer Science and the **Interested** stage. Save the draft, preview the audience, review the eligibility results and request approval. As the second manager, open the same campaign, approve it, queue it and refresh the delivery report. Return to **Management dashboard** for the latest operational results.
8. Optionally open **Integration diagnostics → Lifecycle**. Inspect a request to show its correlation ID, attempt, provider response ID and callbacks. Choose **Delayed** when creating a demo request to hold delivery, then use the inspector to send or replay a callback. Compare an accepted request with the **Unknown** SMS on Ojas. Unknown submissions without a provider ID use the manager reconciliation action.

## Rehearse again

Running the seeder again on `admissions.localhost` adds missing fixtures under their known identities. It preserves operational records and changes made during rehearsal.

```sh
docker compose exec app bench --site admissions.localhost execute university_communications.seed.seed_demo
```

To return Tara to **New** and **Unassigned**, explicitly confirm the scoped restore from the command line.

```sh
docker compose exec app bench --site admissions.localhost execute university_communications.founder_demo.reset_demo --kwargs '{"confirm":"restore-founder-intake"}'
```

The restore requires the enabled `admissions.localhost` site, the exact fixture key and its demo flag. Finish or reconcile pending communications and active calls first. The operation preserves other enquiries, consent, communication history, tasks and campaigns. For another campaign demonstration, create a fresh draft.
