# Domain API: business-owned vocabulary for API contracts

A worked example of one idea: **product owners own what a business term means;
engineers own how it appears on the wire.** A versioned vocabulary holds the
approved meaning, and a CI gate checks that every API contract (OpenAPI, Proto,
AsyncAPI) uses it.

The example domain is a generic brokerage (orders, accounts, P&L). All names,
teams, systems, and hosts are illustrative.

## What is worth looking at

- **A gradual gate instead of a big switch.** `vocab lint` runs in `report`
  (annotate only), `ratchet` (existing fields are grandfathered in a
  baseline, new fields must be canonical), or `strict` mode. That lets you
  adopt it on legacy APIs without breaking them on day one.
- **Legacy names as data, not code.** Old field names and enum values are
  registered as aliases of a canonical concept, each with a sunset date.
  `vocab adapter` generates the translation table from them, so a new legacy
  mapping is a one-line YAML change, not a code change in several services.
- **Who approves what.** Product owners approve meaning; engineers approve the
  representation and its compatibility. Neither can approve on the other's
  behalf. See [the design](introduction/docs/business-owned-workflow.md).

## Layout

Each top-level folder models a **separate repository** in a real rollout. They
are kept together here so the example is easy to clone and read.

| Folder | Role |
|---|---|
| [domain-vocabulary](domain-vocabulary/README.md) | Approved concepts and domain profiles, plus the `vocab` compiler, linter, and CLI |
| [domain-catalog-service](domain-catalog-service/README.md) | Local pilot UI for browsing the catalog and proposing changes |
| [brokerage-orders-api](brokerage-orders-api/README.md) | A service that owns its own contract and pins a vocabulary version |
| [other-service-examples](other-service-examples/README.md) | CRM and data-lake contracts that show drift and a baseline |
| [introduction](introduction/README.md) | Design, demo script, and production rollout checklist |

## Try it

Requires Python 3.11+. Run from the repository root:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e 'domain-vocabulary[test]' -r domain-catalog-service/requirements.txt
(cd domain-vocabulary && pytest -q)
(cd domain-catalog-service && pytest -q)
```

Then see the gate catch an undefined enum value in a contract:

```bash
domain-catalog-service/scripts/demo-ci.sh clean     # passes
domain-catalog-service/scripts/demo-ci.sh expired   # fails: value not in the vocabulary
```

The demo scripts compare against the last commit, so run them after your first
commit. The [SOP](domain-catalog-service/docs/BUSINESS-OWNED-SOP.md) walks
through the browser-based proposal flow.

## Status

This is a local pilot, not a product. Approval in the UI is simulated, there is
no authentication, and publishing immutable registry artifacts is described but
not implemented. The [rollout checklist](introduction/docs/PRODUCTION-ROLLOUT.md)
lists what a production version would need.
