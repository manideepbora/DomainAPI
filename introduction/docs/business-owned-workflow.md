The local pilot can edit existing concept definitions and meanings for
existing enum values, update domain profiles, propose primitive concepts, and
create subdomains under an existing top-level domain. It cannot add enum values,
create top-level domains, or edit service interactions. Approval is simulated;
applying a proposal writes directly to the local YAML checkout.
checkout. It does not implement MR creation, approval verification, immutable artifact
release, or catalog publishing.
# Business-owned domain API: implementation design

Status: partially implemented as a local, unauthenticated pilot. See
[the SOP](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-catalog-service/-/blob/main/docs/BUSINESS-OWNED-SOP.md) for what is runnable. SSO, Git MR integration,
protected-branch approval, and Confluence publishing remain proposals. This
is the target architecture, not a description of deployed controls. Follow
[the production rollout](PRODUCTION-ROLLOUT.md) for implementation order and
exit gates. Git remains authoritative for approved vocabulary.

## Goal: a domain catalog, not just a field glossary

Readers should be able to identify a domain's purpose, business owner,
responsibilities and exclusions, supported interactions, and the concepts used
in its contracts. A domain profile lives alongside the versioned concepts in
`../../domain-vocabulary/vocabulary/domains/<domain>/v1/domain.yaml`; it describes business intent and
points to service-owned contract sources. It does not duplicate operation
schemas or claim an endpoint is deployed. The Orders pilot profile identifies
one verified sample operation, `POST /orders` in the
[Orders OpenAPI contract](https://gitlab.com/tradestation/architecture/sandbox/domain-api/brokerage-orders-api/-/blob/main/specs/orders.openapi.yaml).
Other domains have vocabulary-only pages until their boundaries and real
interactions are agreed and documented. Proto messages alone are not RPCs.

POs approve purpose, ownership boundaries, capability intent, and ubiquitous
language. Service teams confirm supported protocols, operations, versioning,
security and implementation status in their own repositories. An interaction
is published only after its contract and lifecycle state are verified; a
sample must not be presented as a live service. Domain and concept changes
need the same reviewed, versioned release path in the target architecture.

The outcomes are consistency (less conflicting meaning), maintainability
(traceable ownership and fewer duplicated mappings), and adaptability (faster
reviewed changes with compatibility preserved). Measure those against a
baseline before widening the rollout; see the pilot checks in the rollout
guide. The local pilot renders a domain profile and concepts but does not
enforce PO approval for edits to the profile.

## Decision and boundary

Product owners (POs) are the sole approvers of business meaning. Engineers own
the representation in Proto/Buf, AsyncAPI, and other IDLs, plus compatibility,
security, and delivery. Engineering may reject an unsafe implementation but may
not approve a semantic change on a PO's behalf. An unavailable PO requires an
explicitly delegated business approver, not an engineering override.

Git on the protected branch is the source of truth for **approved** vocabulary.
A business-friendly interface holds **proposed** changes. Two-way integration
means proposals go from the interface to Git as merge requests (MRs), and
approved Git commits flow back to the published catalog. It does not mean
independent edits to two copies of an approved definition are reconciled by
last-write-wins. No draft, comment, AI response, or unmerged MR is authoritative.

For production, use a small authenticated form linked from each Confluence
concept page. Confluence remains the searchable, published reading surface.
This avoids parsing arbitrary rich-text edits or relying on Confluence page
permissions as a business approval mechanism. A Confluence-native form can
replace the web form later if it supplies the same structured input, identity,
revision, and approval guarantees.

Pin a versioned registry artifact in each service rather than reading the
vocabulary repository's moving default branch during every build. A bad merge
upstream should not change the result of an unchanged service build. Keep
known legacy names and values as explicit aliases with mappings to canonical
values; do not force a public API to break just to adopt the vocabulary.

## Roles and data ownership

| Actor | Can edit or approve | Cannot do |
|---|---|---|
| Domain PO or delegated business approver | Draft and approve meaning, business name, example and counterexample, allowed business values, intended lifecycle, and equivalence of legacy terms | Change technical representation or approve their own unreviewed revision implicitly |
| Engineer / domain steward | Propose changes, implement types, IDs, schema bindings, adapters, and migrations; approve technical feasibility | Self-approve semantic changes, even when editing YAML directly |
| Integration service | Translate drafts to MRs, record approvals, check identities, publish approved pages | Merge without required approvals or rewrite a conflicting draft |
| Consumer | Read a pinned, approved registry version | Read drafts as canonical vocabulary |

Store `business_owner` (stable directory group or subject, not a free-form
email) separately from the concept's `tech_owner` field. Service contracts may
continue to use `x-owner` for service ownership; it is a separate field. Resolve the
authorized PO or delegate from a centrally administered domain-to-owner map;
do not let a proposed edit grant its author approval rights. Changes to that
map require a separate administrative approval. Keep an audit trail of who
approved each meaning and when. Business ownership of the *meaning* does not
imply that POs must edit `.proto` or `.asyncapi.yaml` files.

## Data contract

Retain `../../domain-vocabulary/vocabulary/domains/<domain>/v1/concepts.yaml` and the existing stable
concept ID (`<domain>/v1/<name>`). Do not rename an existing ID in place: add a
new concept and deprecate the old one with an explicit migration when identity
or meaning changes. Extend the compiler and serialized registry to expose
`business_owner` and business-owned fields; use `tech_owner` for the engineering
steward. A pilot concept proposal contains:

- Stable ID (assigned once), domain, requested business name, definition,
  inclusion/exclusion examples, business owner, and rationale.
- For an enum: the meaning of each canonical value. When values live in
  `enums.yaml`, the MR updates that file as well as the concept definition.
- If replacing a term: old term, proposed equivalence, replacement, and
  lifecycle decision. Engineering supplies storage types, formats, wire
  compatibility, and alias adapter details for technical review.

The form edits an explicit allowlist of business fields. A parser builds the
YAML change; never scrape arbitrary Confluence HTML or round-trip the whole
page into YAML. Every concept page links to its stable ID, published Git
revision and registry version, and to the form's `Suggest change` action.
Approved pages are visibly marked as published; drafts are never displayed
as though they were published definitions.

## Workflow and state transitions

`draft -> submitted -> awaiting-business-approval -> business-approved ->
technical-review -> merged -> published`. `conflict` and `rejected` are
recoverable draft states; an approval becomes invalid when a business-owned
field changes.

1. PO opens the form from the published page (or creates a new concept). The
   service captures concept ID, base Git commit, canonical business-field hash,
   and author identity from SSO. Saving a draft has no effect on consumers.
2. Submit validates required fields and checks whether the concept changed
   since the base commit. If it did, show a field-level difference and require
   the PO to revise against the new base; never silently overwrite Git.
3. The service creates or updates one MR per proposal, restricted to the
   affected vocabulary files. It posts a human-readable before/after summary
   and a link back to the draft. A technical change made directly in Git also
   opens an approval request in the form when it changes business fields.
4. The authorized PO sees the exact business-field diff in the interface and
   explicitly approves or rejects it. Store the decision outside the MR branch
   as an audit record bound to the concept ID, target base, canonicalized
   business-field hash, PO SSO identity, timestamp, and MR ID. An MR comment,
   a self-declared YAML `approved: true`, or an AI suggestion is not approval.
5. The protected-branch merge check retrieves the approval record through an
   authenticated service API, verifies the approver is authorized, and
   recomputes the business-field hash from the proposed YAML. Fail closed if
   approval is missing, stale, or the service is unavailable. Technical checks
   compile the registry and review IDL/compatibility and adapter changes.
6. After merge, build and publish a new immutable registry artifact. Only
   then update the approved Confluence page by stable concept ID; include the
   commit, registry version, and last successful publication time. Services
   keep their pinned version until they explicitly upgrade.

If engineering changes only technical fields, PO re-approval is not needed
unless the change alters business meaning or a permitted value. If an MR is
rebased with identical business content, require a fresh base check but not a
new PO decision; if business content changes, clear approval. The merge gate
must detect business changes to `concepts.yaml`, `enums.yaml`, and
`deprecations.yaml`, including direct Git edits, additions, and deletions.

## Sync reliability and security

- Use a service account for Git and Confluence API calls, least-privilege
  scopes, managed secret rotation, and SSO identity for business decisions.
- Key drafts/MRs/pages by stable concept ID rather than title; retries update
  the same MR or page. Record Git base commit and Confluence page version for
  optimistic concurrency. Reconcile periodically for missed events.
- Publish only from the protected Git branch. Confluence edits to a published
  page are not ingested as definitions; keep it read-only for normal users or
  restore generated content and direct users to `Suggest change`. Comments
  remain discussion, not approval.
- On Git-to-Confluence failure, retain the approved Git version, show the
  catalog as out of date, retry safely, and alert an operator. On interface-to-
  Git failure, leave the draft intact and show a retryable error. Never report
  an MR as merged or a catalog as current until verified.
- Log draft creation, proposals, approvals, rejections, merges, publication,
  conflicts, and retries with concept ID and correlation ID. Never put secrets
  or personal access tokens in the vocabulary artifact.

## Delivery boundary

The local pilot can edit existing concept definitions and meanings for
existing enum values, update domain profiles, propose primitive concepts, and
create subdomains under an existing top-level domain. It cannot add enum values,
create top-level domains, or edit service interactions. Approval is simulated;
applying a proposal writes directly to the local YAML checkout.
The pilot does not implement MR creation, approval verification, immutable
artifact release, or catalog publishing. NuGet packages and AI discovery may consume
approved registry versions later, but neither can approve or redefine a
concept. See [the rollout](PRODUCTION-ROLLOUT.md) for prerequisites, test cases,
and production sign-off.