# Architect demo: one concept through the governance workflow

**Audience:** architecture, product, service, and platform leads. **Duration:** 30 minutes.
**Goal:** agree on the domain hierarchy, ownership handoffs, the point where a
definition becomes authoritative, and how a service adopts and validates it.
Follow a proposed Brokerage subdomain from the UI to a local Git diff for
developer review.

Presentation slides for opening and closing the session are available in
[ARCHITECT-DEMO-SLIDES.md](ARCHITECT-DEMO-SLIDES.md).

## Show this map throughout

Product owner (PO) proposes meaning -> PO reviews the exact change -> engineering reviews the
vocabulary diff -> reviewed Git merge -> versioned registry -> service chooses
its pinned version -> contract validation -> catalog presents approved meaning.

The browser proposal, demo approval, local YAML apply, local registry build,
catalog preview, local lint, and the local gate simulation are runnable here. Git merge enforcement,
immutable release, service upgrade, and catalog publication are **intended
handoffs**, not automated steps demonstrated by this POC. Do not describe a
local preview or a click on **Approve in demo** as a published approval.

## What the demo proves (and what it does not)

### What this demo proves
1. **POs propose and review business meaning without touching code or schemas:**
   POs work in business terms in the browser: they propose a subdomain or edit a domain profile or a concept's definition (for example `orders/v1/order_status`, with its owner, description, and canonical values), then review an exact before/after diff. No Protobuf or OpenAPI syntax required.
2. **The web UI is a drafting tool, not a backdoor into production:**
   Submitting and approving in the UI does not push to production, modify central Git branches directly, or touch live services. Authority lives in reviewed Git MRs and code review.
3. **Service teams remain decoupled via pinned versioning:**
   The `brokerage-orders-api` contract pins version label `2026.Q3.1`. The local demo builds a version-labelled artifact for that pin; it is not an immutable or approved release. In the target workflow, services consume immutable artifacts and upgrade through reviewed changes.
4. **Local contract validation detects semantic drift:**
   OpenAPI (`x-concept`) and Proto (`[(ts.vocabulary.concept)]`) contracts carry concept references checked by `vocab lint`. A local simulation of the CI gate shows that a contract with an undefined enum value or an unmapped new field fails; a required, centrally enforced CI merge gate is production work.
5. **Local design-time discovery:** the home page shows domain owners; the Orders page combines purpose, boundary, vocabulary and a sample operation. The catalog links to the service-owned OpenAPI file only when it can find `POST /orders` in that local contract. This neither verifies deployment nor provides a callable endpoint.
6. **Local domain modeling:** Brokerage is shown as the parent domain of Accounts and Orders. A PO can expand **Propose changes** to update profile purpose, owner, and boundary; API interactions remain service-owned. A PO can also propose another subdomain, review it, and apply it to the local YAML checkout; the resulting Git diff is ready for developer review. The demo does not create or push an MR.

### What this demo does NOT claim (managing expectations)
- **Not a production deployment yet:** Authentication, SSO, GitLab API webhooks, and automated Confluence sync are production rollout gates (see [PRODUCTION-ROLLOUT.md](PRODUCTION-ROLLOUT.md)), not part of this local pilot.
- **Not an IDL generator:** We do not synthesize Proto or OpenAPI schemas from YAML. Service teams write and own their contracts; the vocabulary validates semantic references.
- **Not automated legacy contract ingestion:** Onboarding existing brownfield services requires a separate, reviewed baseline step (`vocab init`), not a single-click UI import.

## Prepare before the meeting

Run every command in this guide from the `domain-api/` folder (the parent of
the sibling repositories). Commands that need a specific repository use a
`( cd <repo> && ... )` subshell or `git -C <repo>`, so you stay in
`domain-api/`.

- Use a clean, disposable checkout of the sibling repositories; inspect any
  existing changes before starting. The proposal will modify the vocabulary
  checkout. Do not use production data or expose the demo server beyond loopback.
- Follow the [local pilot SOP](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-catalog-service/-/blob/main/docs/BUSINESS-OWNED-SOP.md)
  to install the catalog service and vocabulary tooling.
- Run `( cd domain-vocabulary && python -m vocab build )` before the
  presentation so the Orders sample's pinned `2026.Q3.1` local artifact is
  generated from the current checkout. This is a mutable demo artifact, not an
  approved or immutable release; confirm the printed version and digest before
  rehearsing.
- Open two terminals in `domain-api/` and activate the virtual environment in
  both with `. domain-catalog-service/.venv/bin/activate`. Start the form in
  the first; use the second for Git, `vocab`, and the gate simulator:

  ```bash
  ( cd domain-catalog-service && VOCAB_LOCAL_DEMO=1 python -m domain_catalog_service.web )
  ```

  Open `http://127.0.0.1:8765/` and confirm the page says `LOCAL PILOT`. Use
  the SOP for the detailed browser actions.
- Rehearse `( cd domain-vocabulary && python -m vocab lint ../brokerage-orders-api )`
  and `domain-catalog-service/scripts/demo-ci.sh` with `clean`, `expired`, and
  `new-field`. Keep the
  [Orders OpenAPI contract](https://gitlab.com/tradestation/architecture/sandbox/domain-api/brokerage-orders-api/-/blob/main/specs/orders.openapi.yaml),
  [Orders Proto contract](https://gitlab.com/tradestation/architecture/sandbox/domain-api/brokerage-orders-api/-/blob/main/specs/orders.proto),
  and [Orders concept](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-vocabulary/-/blob/main/vocabulary/domains/orders/v1/concepts.yaml)
  open. Zoom in enough for the back row to read the diff.
- Prepare the Positions subdomain proposal text (ID `positions`, purpose,
  business owner, responsibilities, and exclusions). Save the passing lint
  output and the gate simulator's `expired` and `new-field` output as fallbacks
  to a live run.
- After rehearsing, reset so the live proposal is not rejected. Stop the form,
  then run:

  ```bash
  git -C domain-vocabulary reset -q                  # undo git add -N
  git -C domain-vocabulary restore .                 # undo edits to existing YAML
  rm -rf domain-vocabulary/vocabulary/domains/positions
  rm -f domain-catalog-service/var/business-drafts.sqlite3   # clear rehearsal proposals
  git -C domain-vocabulary status                    # must be clean
  ```

  Any leftover `positions` folder, even an empty one, makes the live proposal
  fail with "that domain ID already exists". Restart the form afterward.

## Run of show

| Time | Role and live action | Governance point to say aloud |
|---|---|---|
| 0-2 min | Show the workflow map above and identify the PO, engineering, and service-team lanes. | "Watch who can change meaning, who owns the API, and when consumers see a new version." |
| 2-6 min | Scan the catalog hierarchy: Brokerage domain, Orders subdomain, owners, purpose, vocabulary, and the verified-local-contract link for sample `POST /orders`. | The catalog makes the domain boundary and service contract easier to locate. `sample` and local contract verification do not establish a live endpoint. |
| 6-12 min | On Brokerage, propose a Positions subdomain. Enter the ID `positions` (lowercase letters, digits, and `_` only), display name `Positions`, purpose, business owner, responsibilities, and exclusions; review the proposal and select **Approve in demo**. | The PO can define a new subdomain without editing YAML. The current Brokerage owner is the simulated approver. |
| 12-16 min | Select **Apply to local YAML**. Run `git -C domain-vocabulary add -N vocabulary/domains/positions/v1/domain.yaml vocabulary/domains/positions/v1/concepts.yaml`, then inspect with `git -C domain-vocabulary diff`. | The local apply creates reviewable Git changes. This is not an MR and nothing is pushed; a developer still reviews and submits it. |
| 16-19 min | Return to the catalog and open Positions. On Brokerage, expand **Propose changes** and review the editable business profile fields. | The hierarchy refreshes from the new profile. Purpose, owner, and boundary are business-profile data; API interactions remain service-owned. Primitive concepts are supported, but enum and top-level domain creation are not. |
| 19-20 min | Run `( cd domain-vocabulary && python -m vocab catalog )` and inspect the local preview. | This is not a Confluence publication or approved release. The intended authority transition is a reviewed merge followed by an immutable, versioned artifact. |
| 20-25 min | Open the Orders OpenAPI `order_status` property and its `x-concept` reference. Show that the Proto sample uses the same concept-option pattern. Run `( cd domain-vocabulary && python -m vocab lint ../brokerage-orders-api )` against the **prebuilt local artifact**. | The service team owns its contracts and chosen vocabulary version. The local run checks those contracts against the artifact generated before the proposal, not the just-edited draft. *Optional, if time permits:* [backward compatibility](#optional-backward-compatibility). |
| 25-28 min | Run the local gate simulator from `domain-api/`: `domain-catalog-service/scripts/demo-ci.sh clean` (passes), then `expired` (adds an undefined `order_status` value) and `new-field` (adds `cancel_reason` with no `x-concept`); both fail. Each run shows the contract diff and the output of `vocab lint . --mode strict`, the same command as the CI gate job, on a temporary copy. If time allows, take a change from the room, make it in the working tree, run `demo-ci.sh live`, and then `git -C brokerage-orders-api restore specs/`. | "A team cannot ship a value or a business term the PO has not defined; the fix is a proposal to the business owner." This is a local simulation: only the gate runs, and the gate settings currently sit in the service's own `.gitlab-ci.yml`, so a team could switch to `mode: report`. Central enforcement and branch protection are production gates. |
| 28-30 min | Return to the workflow map; mark the demonstrated steps and intended integration points. Ask for the decisions below. | Governance is the combination of role ownership, review, versioned adoption, and contract checks; no single UI screen enforces the whole path. |

### Optional: backward compatibility

Show this only if time permits, during the 20-25 min segment while
`order_status` is on screen; otherwise skip it and use the Q&A note below if
someone asks how existing systems comply. Allow 1-2 minutes. Run from
`domain-api/`:

```bash
( cd domain-vocabulary && python -m vocab show orders/v1/order_status )
( cd domain-vocabulary && python -m vocab adapter --domain orders )
```

`vocab show` lists each legacy system's field and value mapped to the
canonical value, with a sunset per source: for example OXC `ord_status = 0`
and CRM `OrderStatus = Active` map to `open` with sunset 2027-Q1, while the
external WebAPI `status = WORKING` is permanent. `vocab adapter` generates the
boundary translation config (12 Orders mappings) from that table into
`domain-vocabulary/artifacts/oxs-adapter.yaml`, which Git ignores.

Say aloud: "Legacy systems do not have to change on day one. Their old names
and values are registered with an owner and a sunset and translated at the
boundary; new contracts can use only canonical terms." The pilot generates the
adapter configuration only; it does not include a runtime adapter.

**Q&A note (whether or not you show it):** sunset dates are recorded but not
yet enforced; nothing fails after a sunset passes. The service breaking-change
check (`vocab diff`) currently requires only a major version bump; it does not
yet verify the deprecation entry or a six-month sunset, and changes to the
vocabulary itself are not yet checked for compatibility. All three are
production rollout work.

## If something fails, and scope

If a command fails during the meeting, show its rehearsed output, state what
was and was not demonstrated, and move on to the next handoff. Do not rebuild
the local `2026.Q3.1` artifact after applying demo proposals and present it as
an approved release; the version label and digest do not establish approval or
immutability.

This demo starts from an existing Brokerage domain and a pre-existing service
contract, not an import of real legacy contracts. It can add subdomains beneath
an existing top-level domain, primitive concepts under an existing domain, and
change domain ownership. It cannot create top-level domains or enum tables, and
it does not create MRs or map fields in a service-owned IDL. Existing services
still need a separate, reviewed inventory and baseline before validation is
enforced.

## Decision to request

Ask the room to confirm: (1) PO ownership of business meaning versus service
ownership of contract and compatibility, (2) the proposed approval-before-merge
and versioned-adoption handoffs, and (3) which domain and service will exercise
this workflow next. Capture objections against a specific handoff or control,
with an owner for resolving each one. The [architecture design](business-owned-workflow.md)
and [rollout gates](PRODUCTION-ROLLOUT.md) contain the target implementation
details for follow-up, not the main live-demo narrative.