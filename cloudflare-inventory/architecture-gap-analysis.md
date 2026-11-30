# Little Oaks Cloudflare architecture gap analysis

**Status:** Preliminary comparison only. Live account and `littleoaksmontessori.ug` zone were not authenticated, so none of the Cloudflare resource gaps below mean that a resource is absent. No provisioning or DNS changes are authorized or performed.

## Current state evidenced in the repository

- Little Oaks is a Vite static site with a Vercel build configuration (`products/verticals/little-oaks/vercel.json`). Its production E2E workflow uses `little-oaks-one.vercel.app`.
- The enquiry form currently posts directly from browser code to Supabase `/rest/v1/enquiries`. On success, the browser opens WhatsApp. This persistence-before-WhatsApp behavior must be retained.
- The product deployment contract assigns API, authentication, tenancy, authorization, and RBAC to the A1OS platform (`A1OS_DEPLOYMENT.json`); the direct Supabase enquiry call is an integration that bypasses that contract.
- `littleoaksmontessori.ug` appears as the site's canonical domain, but there is no verified DNS/zone state in this investigation.
- The only checked-in Cloudflare Worker configuration is A1OS's health checker, with a five-minute Cron, KV placeholder IDs, Analytics Engine binding, and observability. It is not a Little Oaks website/API deployment and its deployed status is unknown.
- A different tunnel hostname, `little-oaks.pyongcity.org`, is documented for A1OS local services. Do not treat it as the requested Little Oaks domain or reuse its routes without explicit approval.

## Target capability mapping and gaps

| Capability | Proposed Little Oaks target | Account evidence / gap |
|---|---|---|
| Website hosting | Cloudflare Worker with Static Assets for the Vite build, with staging and production separated | No Little Oaks Worker configuration, deployment, route, or Pages project was verified. Whether to retain Pages instead must be decided after inventory. |
| Enquiry API and persistence | A1OS API boundary with a tenant-authorized D1 persistence path; no browser-held database write credential | No D1 database, ID, schema, binding, or migration was verified. Current form writes directly to Supabase. |
| Enquiry delivery | Persist first; retain the WhatsApp handoff only after a successful save | Current UI implements this behavior. The new API must preserve validation, error display, duplicate protection, and successful handoff. |
| Queue / consumer | None for the current synchronous save. Add a queue only if asynchronous notifications or processing become a confirmed requirement | Queue inventory and entitlement are unverified. Avoid creating a second task system or queue without a demonstrated requirement. |
| Object storage | No R2 requirement found in the Little Oaks UI inspected | Bucket inventory and entitlement are unverified. Do not provision R2 for this flow unless uploads or other object-storage needs are confirmed. |
| Workflow / Container | Not needed for the current website/enquiry path | Inventory and entitlements are unverified; no Little Oaks code requirement was identified. |
| Domain, DNS, TLS, routing | Bind the approved production hostname to the chosen Cloudflare site/API entry point after verifying its zone and existing records | Zone existence, account ownership, DNS records, proxy status, nameservers, and Worker routes are unknown. No DNS changes were made. |
| Security / abuse controls | Server-side schema validation, rate limiting, tenant authorization, no database write credential in browser code, safe logging, and an abuse-control decision for public enquiry submission | No Cloudflare security configuration or entitlement was verified. The public enquiry endpoint needs an explicit abuse policy before cutover. |
| Migration / rollback | Export and reconcile existing enquiries before switching writes; retain a reversible cutover to the current provider until acceptance and soak gates pass | Supabase data volume/schema, backup, retention, and rollback readiness were not inspected here. Do not retire Supabase or Vercel yet. |

## Resource comparison

The prior A1OS proposal included an API Worker, D1 databases, task Queues/DLQ, R2, Workflows, and a health checker. For Little Oaks specifically:

- The existing health-checker config is repository evidence only, not proof of an account resource; it is not the application Worker.
- A Little Oaks static-site/API route and an appropriate D1 persistence path are the likely required capabilities. Whether they should be dedicated or use the A1OS shared platform API/database must follow the existing tenancy contract and data-isolation requirements.
- A task queue, DLQ, R2 bucket, Workflow, and Container are not established requirements for the current enquiry flow. Do not provision them just to match the broader platform proposal.
- Account plan, Workers/D1 limits, custom-domain eligibility, and feature entitlements remain unverified.
- No resource conflicts can be determined without the authenticated account/zone inventory. In particular, PyongLive resources must remain excluded.

## Required sequence after read-only inventory access

1. Enumerate the Cloudflare account and exact zone using read-only credentials. Record IDs, plan, statuses, bindings, deployed versions, routes, DNS proxy states, and applicable limits. Keep PyongLive resources excluded.
2. Confirm domain ownership/current DNS and the intended public hostnames. Resolve whether the target is `littleoaksmontessori.ug` or another host; do not change DNS at this stage.
3. Inspect the A1OS API's tenancy/auth contracts and inspect/export the existing Supabase enquiry schema, policies, and rows. Design a D1 migration preserving fields, timestamps, consent/retention expectations, and access controls.
4. Implement and test a server-side enquiry endpoint behind the A1OS API boundary. Preserve save-before-WhatsApp UX; add validation, rate limiting/abuse controls, idempotency, and safe error handling. Do not return or log sensitive payloads unnecessarily.
5. Deploy only to an isolated staging environment after separate approval. Validate migrated data by row counts and stable checksums, and verify both authorized operations and denial cases.
6. With explicit production cutover authorization, switch the confirmed domain/API route, submit a uniquely marked test enquiry, and independently verify the D1 row and user-visible success behavior.
7. Keep Vercel/Supabase available for rollback through the agreed soak period. Retire only after reconciliation, monitoring, and rollback gates pass and that retirement is separately authorized.

## Measurable acceptance gates

- Read-only inventory identifies the account and zone IDs and records each requested resource category; unknown values are explicitly labeled, not treated as absent.
- D1 schema migration applies cleanly in staging; migrated row counts and deterministic checksums match the source export, with documented handling for any excluded or malformed rows.
- Unauthenticated or cross-tenant access to stored enquiries is denied; the public form permits only the intended create operation and does not expose enquiry records.
- Invalid payloads and abusive request rates are rejected safely; secrets and full enquiry payloads do not appear in client responses or logs.
- A unique E2E enquiry is persisted exactly once, and the WhatsApp handoff occurs only after successful persistence.
- Failure responses leave a visible retry path without falsely reporting success; rollback to the prior path remains available through the soak period.
- No Vercel/Supabase decommissioning or DNS/nameserver change occurs until the preceding production gates pass and separate authorization is granted.

## Current blocker and next action

The current blocker is authenticated read-only access: Wrangler is absent, no Cloudflare API credential was found in the process environment or repository secret/variable names, no Cloudflare remote MCP integration is exposed, and the locally available old tunnel certificate was rejected as unauthorized. The exact next action is for an account administrator to provide a least-privilege read-only Cloudflare API credential through a secure local credential mechanism (or enable the authenticated read-only Cloudflare MCP integration). Then rerun the account and zone inventory. Do not paste credentials into chat, and do not provision resources before that inventory and separate approval.
