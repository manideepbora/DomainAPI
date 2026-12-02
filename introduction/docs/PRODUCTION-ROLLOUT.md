# Production rollout: business-owned domain APIs

This is an ordered checklist for turning the [local pilot](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-catalog-service/-/blob/main/docs/BUSINESS-OWNED-SOP.md)
into a service that teams can rely on. The pilot is **not production-ready**:
its approval button has no login, its drafts live in local SQLite, and
"Apply to local YAML" writes directly to a checkout. Complete each gate below
before expanding to the next one. The [implementation design](business-owned-workflow.md)
contains the detailed data and approval contracts.

## The operating model

- **Product owner (PO):** owns business meaning and approves the exact proposed
  definition and permitted values. A delegate must be another authorized
  business approver, not an engineer acting as the PO.
- **Service team:** owns the technical Proto, AsyncAPI, or OpenAPI contract in
  its service repository and the corresponding implementation. Engineers can
  open Git merge requests (MRs); they cannot approve business meaning.
- **Platform team:** operates the authoring service, shared validation, release
  registry, and catalog publisher.
- **Git on a protected branch:** is the authoritative record of *approved*
  vocabulary. The UI holds drafts and approvals; Confluence shows published
  content. Neither is a second editable copy of approved definitions.

The normal path is: **PO proposes in the UI -> bot opens an MR -> PO approves
the exact business change -> engineers review technical effects -> required
checks pass -> merge -> versioned registry releases -> catalog updates ->
service teams upgrade their pinned version.** Direct Git MRs follow the same
PO approval rule if they change meaning.

## 1. Agree on scope and owners

**Responsible:** product lead, architecture, platform lead, one pilot service
team. Choose one domain and a small number of representative APIs first.

- [ ] Name the domain PO and a delegated business backup in a centrally managed
  identity group. Name an engineering steward and the platform operator.
- [ ] Decide which fields are business-owned (definition, value meanings,
  examples, lifecycle) and which are technical (wire type, formats, aliases,
  compatibility). Decide who assigns stable concept IDs and handles disputes.
- [ ] Confirm the Git host and its required-check/branch-protection capabilities,
  SSO provider, Confluence edition and API, artifact registry, Kubernetes
  environment, retention rules, and incident owner.
- [ ] Agree on a business response target and an escalation path when the PO is
  unavailable. An emergency exception must be time-limited, recorded, and
  approved by an authorized business delegate.
- [ ] Ask the PO to define the pilot domain's purpose, owned responsibilities,
  exclusions, and capability intents. Ask the service team to verify the
  actual operations and contract locations before recording them in a domain
  profile; label samples and planned interactions distinctly from live ones.

**Exit gate:** named owners, the pilot domain, permissions, and the above
decisions and domain boundary are documented and signed off. Do not hardcode a demo identity or
use a personal API token to fill an unresolved decision.

## 2. Inventory and reconcile existing APIs

**Responsible:** service teams inventory; POs confirm meaning; platform
provides tooling. Keep each service's Proto/AsyncAPI/OpenAPI source with its
implementation. Do not move all service contracts into the vocabulary repo.

- [ ] List source repository, API version, consumers, field name, wire type,
  values, and owner for each existing contract. Use real parsers or compiled
  descriptors for supported formats; test `$ref`, nested schemas, imports,
  and enums against representative production specs before bulk import.
- [ ] Group *candidate* equivalents (for example `ord_status` and
  `order_status`). Ask the PO whether they truly express one meaning. Do not
  infer equivalence from spelling or an AI suggestion alone.
- [ ] Record one approved concept per meaning. Document existing names and value
  translations as aliases, preserving external contracts that cannot change.
- [ ] For each service, map fields to approved concepts, record unresolved ones,
  and create a reviewed baseline for legacy drift. Never silently rewrite
  public API names, types, or values during onboarding.

**Exit gate:** the PO accepts the pilot concepts and unmapped backlog; service
owners sign off the inventory. The published inventory identifies which
existing fields are exempt and why.

## 3. Make the vocabulary and validator trustworthy

**Responsible:** platform team with the pilot service team.

- [ ] Extend vocabulary validation to reject missing or invalid ownership,
  duplicate IDs, unsupported types, and invalid enum/alias mappings. Keep
  business ownership separate from engineering ownership.
- [ ] Replace prototype-only readers with tested OpenAPI/AsyncAPI/Proto parsing
  for the actual IDL versions in use. Check concept reference, wire name,
  type, enum values, deprecation, and compatibility at the right schema
  locations. Do not mistake generated .NET `OrderStatus` casing for a wire
  name mismatch.
- [ ] Fix the legacy ratchet before relying on it: a baseline must bind to the
  old field's definition, not just its name, so a changed baselined field is
  revalidated. Give provisional concepts a persisted creation date and
  enforce the expiry, or disable that path until implemented.
- [ ] Package one versioned validator and one immutable, digest-checked vocabulary
  registry. Test that missing/mismatched versions **fail**, rather than
  falling back silently to current source.

**Exit gate:** tests using real service contracts show an incorrect name,
string-versus-number type, enum value, and changed baselined field all fail.
An approved legacy field still passes under its recorded baseline.

## 4. Replace the local UI with an authenticated proposal service

**Responsible:** platform team and identity/security owners.

- [ ] Put the service behind SSO. Read PO/delegate membership from the approved
  group mapping, not from an editable concept field or user-supplied form.
- [ ] Replace local SQLite with a backed-up external draft/audit database.
  Capture the proposal's concept ID, source Git revision, business-field
  digest, author, status, and timestamp. Keep audit records separate from
  the MR branch.
- [ ] Replace **Apply to local YAML** with a least-privilege service account that
  creates or updates an MR. The bot may propose changes but must not push to
  the protected branch or merge its own MR. Show the PO a business-language
  before/after view, including enum meanings.
- [ ] If Git changed while a draft was open, show the difference and require a
  refreshed proposal. Invalidate approval whenever approved business fields
  change. Retry requests idempotently so a webhook retry cannot create
  duplicate MRs or approvals.
- [ ] Support reviewed proposals for domain business-profile fields (owner,
  purpose, owns, and does-not-own), new concepts, and ownership changes. Keep
  service interactions and deployment metadata under service/platform ownership.
  Validate stable-ID uniqueness, supported types, required technical and
  business owners, and enum definitions; define domain onboarding separately. Require approval
  from the current owner for a transfer and acceptance/authorization by the
  proposed owner. Make explicit whether individual concept ownership changes
  with domain ownership; never silently reassign it.
- [ ] Formalize the domain/subdomain taxonomy and migration rules. Validate
  parent IDs, cycles, maximum hierarchy depth, ownership inheritance, and
  whether concepts retain independent ownership. New subdomain proposals must
  create reviewed domain profiles and initialize their vocabulary path without
  changing existing concept IDs.
- [ ] Replace local apply with a developer-reviewed MR for subdomain creation
  and profile changes. Bind the PO approval to the generated files and base Git
  revision; require engineering review before merge. Keep the demo's local Git
  diff as a preview only, not an authorization record.

**Exit gate:** a nontechnical PO can submit and approve through the browser;
an unauthorized person cannot approve; concurrent edits cannot overwrite
each other; audit records identify the exact approved revision.

## 5. Enforce approval on every route into Git

**Responsible:** Git administrators, platform team, engineering and POs.

- [ ] Protect default branches in the vocabulary and service repositories. Block
  direct pushes and bypassable or optional checks. Require technical review
  for implementation and compatibility decisions.
- [ ] On every vocabulary MR, compare business fields against the target branch
  across concepts, enums, and deprecations, including additions, deletions,
  and direct Git edits. Verify the authorized PO's approval against the
  *proposed content digest*. Reject missing, stale, or unverifiable approval.
- [ ] Run shared service-contract validation against a pinned approved registry
  for every service MR that changes an IDL or baseline. Make changes to
  validator configuration and mode reviewable; do not let a team disable the
  check to release a conflicting schema.
- [ ] Prove the gate in a real runner and branch-protected test repository.
  Attempt an unauthorized semantic edit, an edit after PO approval, a wrong
  wire name, a wrong type, an unknown enum value, and a missing registry
  artifact. All must block. A technical-only edit must not demand a new
  semantic approval unless it changes meaning.

**Exit gate:** the Git host itself rejects those MRs. A green local test or
an example pipeline file is not proof of branch protection.

## 6. Publish and distribute approved definitions

**Responsible:** platform team.

- [ ] After merge, compile and publish an immutable registry version with a
  content digest. Consumer repositories pin it and upgrade by reviewed MR;
  no pipeline clones a moving default branch for validation.
- [ ] From the merged revision, publish the approved catalog to Confluence by
  stable concept ID. Display business owner, registry version, Git revision,
  and publication time; link back to the proposal UI. Keep approved pages
  read-only. Confluence edits and comments do **not** directly alter Git.
- [ ] Add retries and reconciliation for missed events. If catalog publishing
  fails, keep Git authoritative, mark the catalog out of date, and alert an
  operator. Verify that repeated publishes update one page, not duplicates.
- [ ] Publish domain purpose, boundary, verified interactions, and canonical
  terms together. Resolve interaction references to reviewed service-owned
  contracts; do not present sample specs as live endpoints. Include domain
  profile changes in business approval checks and artifact digests.
- [ ] Treat `parent_domain` in the approved domain profiles as the sole
  hierarchy source of truth. Validate that every parent exists, prevent
  cycles and unsupported nesting, and require owner review for hierarchy
  changes while preserving existing concept IDs and paths.
- [ ] Confirm the business owner for Accounts with product leadership. Its
  current profile uses `brokerage-product-owners` because no Accounts-specific
  business-owner group is documented; CODEOWNERS identifies the engineering
  steward and is not proof of business ownership.
- [ ] Generate hierarchy views, catalog pages, and machine-readable directory
  data from the same immutable registry artifact. Do not maintain a second
  hand-edited domain tree in the README or another publication. Publish the
  artifact version/digest and generation time; detect and reconcile stale or
  failed catalog publications.
- [ ] Have service teams own operation IDs, versioned contract locations, technical
  contacts, lifecycle status, environment-specific base URLs, and access
  requirements. Check referenced methods/paths against immutable service-owned
  contracts in CI; reject missing or stale references instead of trusting a
  manually typed catalog entry. Do not put credentials in the directory.
- [ ] Publish a machine-readable, access-controlled design-time directory from
  those reviewed contracts and the approved domain profiles. Verify `live`
  status and endpoint locations against deployment or API-gateway records,
  show verification time and source, and mark missing or stale evidence as
  unverified. Link each operation to its contract and authentication guidance;
  do not infer liveness from an OpenAPI file or use this as runtime service
  discovery without a separate availability design.

**Exit gate:** the PO and service team can trace one approved concept from
approval to merged YAML, pinned registry artifact, service reference, and
Confluence page. A simulated publication failure is visible and recoverable.

## 7. Deploy and operate the service

**Responsible:** platform operations and security. Deploy the web service as
a stateless Kubernetes Deployment with an external database; do not mount a
shared writable Git checkout or run Flask's development server in production.

- [ ] Deploy UI service to Kubernetes as a stateless Deployment (replicated Pods,
  external PostgreSQL/Aurora DB for drafts/audits, no writable Git volume).
- [ ] Build a pinned container image served by a production WSGI server (e.g., Gunicorn).
  Set readiness/liveness probes, resource requests/limits, logs, and metrics.
- [ ] Configure Kubernetes ClusterIP Service, internal Ingress (ALB), TLS, and SSO
  authentication (OIDC/OAuth2 proxy or middleware verifying PO group membership).
- [ ] Set up dedicated service account, least-privilege network/IAM policy, and secrets
  from the organization's secret manager for Git bot tokens, SSO, and DB credentials.
- [ ] Back up and restore the draft/audit database in a staging exercise. Define
  alerts for approval-check failures, publisher lag, rejected proposals,
  sync conflicts, and artifact-registry errors.
- [ ] Test rollout and rollback: an old application version must not reinterpret
  approvals or publish drafts. Roll back the application separately from
  already approved immutable registry versions; do not rewrite published
  versions or silently revert a consumer's API.

**Exit gate:** security and operations approve access, recovery, alerting,
and the rollback exercise. An unauthenticated localhost pilot is never made
public simply by putting it behind an ingress.

## 8. Roll out by domain, not all at once

**Responsible:** product lead, platform lead, service owners.

- [ ] Run one PO and one or two services through the full path in a nonproduction
  environment. Start service validation in report mode; review the findings
  with the team before enabling a blocking ratchet.
- [ ] Move to the corrected ratchet so existing approved exceptions remain but
  new drift fails. Switch a service to strict only after its baseline is
  empty and its owner agrees. Keep external wire compatibility and legacy
  mappings intact during migration.
- [ ] Track adoption: mapped/unmapped fields, new drift caught before merge,
  proposal and approval time, open conflicts, catalog freshness, and number
  of teams that have upgraded their pinned registry. Review these with POs
  and engineers before inviting the next domain.
- [ ] Run a discovery exercise with someone unfamiliar with the pilot domain:
  ask them to locate its purpose, boundary, correct operation and contract,
  and the meaning of a field. Record success without assistance and time to
  answer; fix missing or misleading catalog entries before expanding.
- [ ] Compare that discovery time and the effort to keep entries accurate with
  the team's current workflow before expanding the directory. Retire duplicate
  manual catalogs where possible rather than adding another required entry.
- [ ] Baseline and review three outcomes per domain: **consistency** (percent of
  inventoried fields mapped to approved concepts, plus new semantic conflicts
  caught before merge); **maintainability** (duplicate local mappings and
  percent of changes traceable from PO decision to contract and pinned
  artifact); **adaptability** (median time from proposal to approved adoption,
  plus incompatible changes or consumer incidents). Record counts and the
  observation period; improvement must not come from hiding unresolved work.

**Production decision:** product, platform, security, and pilot service leads
sign off the exit gates together. Do not label the framework production-ready
while approvals, merge checks, registry delivery, or publication are still
simulated. NuGet packages and AI discovery can consume approved artifacts
later; neither becomes an authority over business meaning.