# SOP: business-owned domain vocabulary (local pilot)

This procedure is for the runnable **local pilot**. Product owners edit the
business definition through a browser; engineering reviews and merges the
resulting YAML in Git. The browser's approval button is an unauthenticated
simulation. It is **not** an organizational approval record, merge gate,
Confluence publisher, or replacement for your normal Git review policy.
Production requirements are in [the implementation design](https://gitlab.com/tradestation/architecture/sandbox/domain-api/introduction/-/blob/main/docs/business-owned-workflow.md).
For an ordered implementation and sign-off path, use the
[production rollout guide](https://gitlab.com/tradestation/architecture/sandbox/domain-api/introduction/-/blob/main/docs/PRODUCTION-ROLLOUT.md).

## Roles and prerequisites

- Product owner (PO): decides and explicitly approves meaning and each enum
  value's business definition. For the pilot, `orders/v1/order_status` has the
  business owner `orders-product-owners`; that identifier is illustrative.
- Engineer: checks types, compatibility, existing aliases, downstream effects,
  and proposed Git changes. Only engineers submit the resulting MR.
- Operator: runs the local demo on a trusted machine. Do not expose port 8765
  beyond loopback or treat its simulated identity as real authorization.

> **Run every command in this SOP from the `domain-api/` folder** — the parent
> folder that contains the sibling `domain-catalog-service/`,
> `domain-vocabulary/`, and `brokerage-orders-api/` checkouts. Do not `cd` into
> a repository first. Commands that must run inside a repository use a subshell,
> `( cd <repo> && ... )`, so your terminal stays in `domain-api/` afterward.

Create a virtual environment and install the pilot and sibling tooling:

```bash
# You are in domain-api/
python3 -m venv domain-catalog-service/.venv
. domain-catalog-service/.venv/bin/activate
pip install -r domain-catalog-service/requirements.txt
pip install -e domain-vocabulary
pip install pytest
```

Activate the same virtual environment in every new terminal before running the
commands below: `. domain-catalog-service/.venv/bin/activate`.

Ensure the sibling vocabulary working tree is in the intended state before
creating a proposal. The pilot stores drafts in
`domain-catalog-service/var/business-drafts.sqlite3`
(ignored by Git). Do not place regulated information in drafts.

## Propose and review a change

1. Start the local form (you are in `domain-api/`; leave this terminal running):

   ```bash
   ( cd domain-catalog-service && VOCAB_LOCAL_DEMO=1 python -m domain_catalog_service.web )
   ```

   Open `http://127.0.0.1:8765/` in a browser. The page must say `LOCAL PILOT`.
2. Open **Brokerage**. The page shows Orders as a subdomain. Under
  **Propose a subdomain**, enter an ID (for example, `positions`), display name,
  purpose, business owner, owned responsibilities, and exclusions. Submit to
  create a draft; no vocabulary YAML changes yet.
3. Have the current Brokerage PO review the generated subdomain profile and
  select **Approve in demo**. The engineer selects **Apply to local YAML**.
  The local vocabulary checkout receives `domains/positions/v1/domain.yaml`
  and an empty `concepts.yaml`; the home page then shows Positions under
  Brokerage. Duplicate IDs and stale parent metadata are rejected.
4. In a second terminal (in `domain-api/`), mark the new files intent-to-add so
   Git includes them in the diff without staging their contents, then show the
   proposed developer handoff:

  ```bash
  # You are in domain-api/
  git -C domain-vocabulary add -N vocabulary/domains/positions/v1/domain.yaml \
    vocabulary/domains/positions/v1/concepts.yaml
  git -C domain-vocabulary diff -- vocabulary/domains/brokerage/v1/domain.yaml \
    vocabulary/domains/positions/v1/domain.yaml \
    vocabulary/domains/positions/v1/concepts.yaml
  ```

  This is a local working-tree change only. The demo does not create or push a
  Git MR; a developer would review and submit the change through the normal
  protected workflow.

5. Edit an existing domain profile in the catalog web UI (the browser page from
   step 1). On the home page (`http://127.0.0.1:8765/`), select **Orders** in
   the Brokerage subdomain table to open the Orders domain page
   (`http://127.0.0.1:8765/domain/orders`).

   At the bottom of the Orders domain page, expand **Propose changes**. Under
   **Edit domain profile**, change the business owner, purpose, owned
   responsibilities, or exclusions, then select **Propose profile update**.

   The browser opens the proposal review page, which shows the current and
   proposed profile side by side. Review the full before/after proposal, select
   **Approve in demo**, then **Apply to local YAML**. The change is written to
   `domain-vocabulary/vocabulary/domains/orders/v1/domain.yaml`; inspect it with
   `git -C domain-vocabulary diff`.

   Individual concept owners are not silently reassigned. API interactions
   (**How to interact**) remain service-owned and are not editable in this
   form; the demo approver is illustrative, not verified identity.

6. Edit an existing concept's meaning in the catalog web UI. On the Orders
   domain page, in the **Ubiquitous language** table, select `order_status` to
   open its concept page (`http://127.0.0.1:8765/concept/orders/v1/order_status`).
   Edit its business definition or the meaning of an existing enum value, then
   review, approve, and apply it the same way as step 5.

   This existing-concept form does not change canonical values, aliases, types,
   or service IDL files. Stale proposals are rejected.

7. The engineer reviews the edited vocabulary files in `domain-vocabulary/`,
  then runs the checks (you are in `domain-api/`):

  ```bash
  ( cd domain-catalog-service && python -m pytest tests -q )
  ( cd domain-vocabulary && python -m pytest tests -q )
  ( cd domain-vocabulary && python -m vocab build )
  ( cd domain-vocabulary && python -m vocab catalog )
  ```

  Submit a normal reviewed Git MR under your organization's existing
  protections. Do not merge based solely on the demo's approval state.

8. Show that a service contract which breaks the approved vocabulary is caught
   by the vocabulary gate. This step is from the service team's side: the
   Orders service owns `brokerage-orders-api/specs/orders.openapi.yaml`, but not
   the meaning of `order_status`.

   Run the local gate simulator (you are in `domain-api/`):

   ```bash
   domain-catalog-service/scripts/demo-ci.sh clean       # committed contract: gate passes
   domain-catalog-service/scripts/demo-ci.sh expired     # undefined enum value: gate fails
   domain-catalog-service/scripts/demo-ci.sh new-field   # new field with no concept: gate fails
   ```

   Each scenario extracts the committed contract (`HEAD`) of
   `brokerage-orders-api` to a temporary folder, applies one scripted developer
   change to that copy, shows the diff, and runs the same command as the
   `vocabulary-gate` CI job, `vocab lint . --mode strict`. The vocabulary
   version (`2026.Q3.1`) and `strict` mode are read from the service's own
   `.gitlab-ci.yml`. Only the gate is simulated; build and deploy are not run.
   No Git repository is modified, and the temporary copy is deleted afterward.

   | Scenario | Developer change | Gate finding |
   |---|---|---|
   | `clean` | None | Passes: 11 fields canonical |
   | `expired` | Adds `expired` to the `order_status` enum | `Enum value "expired" is not in the canonical set` |
   | `new-field` | Adds a `cancel_reason` field with no `x-concept` | `Field 'cancel_reason' declares no x-concept` |
   | `working` | Adds legacy value `WORKING` to the enum | Not canonical; `WORKING` is a registered WebAPI alias |
   | `rename` | Renames field `order_status` to `ord_status` | Must be named `order_status`; `ord_status` is a registered OXC alias |
   | `deprecated` | Points `x-concept` at `orders/v1/order_state` | Concept is deprecated; use `orders/v1/order_status` |

   `expired` shows that a team cannot add a value the Orders product owner never
   defined. `new-field` shows that a team cannot introduce a new business term
   without mapping it to an approved concept. In both cases the suggested fix is
   to use an existing concept or propose the change to the business owner, which
   is the workflow in steps 1-6.

   To check a change someone in the room suggests, edit
   `brokerage-orders-api/specs/orders.openapi.yaml` in the working tree, run
   `domain-catalog-service/scripts/demo-ci.sh live`, then discard the edit with
   `git -C brokerage-orders-api restore specs/`. Do not commit it.

   State the limits plainly. This is a local simulation of the intended CI gate,
   not a GitLab pipeline: the service's `.gitlab-ci.yml` references a CI
   component that has not been published or validated on a live runner. The
   gate settings also live in the service's own `.gitlab-ci.yml`, so today a
   team could change `mode: strict` to `mode: report` (the same `expired` error
   then exits 0, not blocking) or remove the gate. Production requires a
   centrally enforced pipeline and branch protection the service team cannot
   change; see the
   [production rollout guide](https://gitlab.com/tradestation/architecture/sandbox/domain-api/introduction/-/blob/main/docs/PRODUCTION-ROLLOUT.md).
   If you rebuilt the registry artifact in step 7 after unreviewed edits, the
   gate checks against those edits; rebuild from a clean vocabulary checkout to
   show the approved definition.

For existing service consumers, pin an approved registry version and use
`x-concept: orders/v1/order_status` in OpenAPI/AsyncAPI or
`(ts.vocabulary.concept) = "orders/v1/order_status"` in Proto. Before
submitting an MR, lint the service from `domain-api/`, for example
`( cd domain-vocabulary && python -m vocab lint ../brokerage-orders-api )`. For pinned service versions, first make the corresponding
registry artifact available locally.
An API's technical representation remains the service team's responsibility.

## Optional catalog link

For a locally generated catalog preview, run from `domain-api/`:

```bash
( cd domain-vocabulary && VOCAB_FORM_BASE_URL=http://127.0.0.1:8765 python -m vocab catalog )
```
 The business-owned
concept page includes **Suggest a change** and its PO identifier. Without
this environment variable the catalog shows the owner but no form URL.
Nothing is published to Confluence by this command.

## When something goes wrong

- `no business owner`: add a reviewed `business_owner` to the concept before
  using the pilot. `tech_owner` identifies the engineering steward.
- `duplicate concept ID`: choose a new canonical name or review the existing
  concept; the form never overwrites an existing ID.
- `domain ID already exists`: choose a new subdomain ID or review the existing
  profile; the form never overwrites a domain directory.
- `no business meaning changed`: the form must contain an actual definition
  change; drafts are not created for identical text.
- `source changed`: inspect the vocabulary changes, then start a new proposal.
  Never resolve a conflict by overwriting the newer version.
- `explicit business approval is required`: review the proposal before
  applying. For production, require a verifiable PO identity and an external
  approval record bound to the proposed revision.
- A local apply has not been merged: discard or revise it using your normal
  Git review workflow. The SQLite record is not proof of an approved release.

## Production go-live checklist

Do not use this pilot as a production approval process until all of these
exist and have been exercised in the target environment:

- SSO authentication and centrally managed business-owner/delegate mapping.
- A proposal-to-Git MR integration, plus a required, fail-closed merge check
  for **all** semantic edits, including domain/subdomain profiles and direct
  Git changes to concept, enum, and deprecation files.
- Revision-bound, auditable PO approval outside the MR branch, with permission
  checks and invalidation when business meaning changes.
- A publisher that writes only merged registry versions to Confluence and
  reports publication failures; an immutable package-registry release flow.
- Confirmed handling of concurrent proposals, retries, incident recovery,
  and real Git/Confluence API credentials stored outside the repository.