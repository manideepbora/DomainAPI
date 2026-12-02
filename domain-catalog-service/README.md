# Domain catalog service

This repository contains the local proposal and browsing pilot. It is separated from the approved vocabulary source so the future service can consume a released registry artifact without owning canonical definitions.

## Local pilot

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
pip install -e ../domain-vocabulary
VOCAB_LOCAL_DEMO=1 python -m domain_catalog_service.web
```

The pilot is unauthenticated, uses local SQLite, and applies approved demo edits to the sibling YAML checkout by default. It does not create merge requests or enforce approval. `VOCABULARY_ARTIFACT` may point to a compiled registry JSON for read-only browsing; this mode does not read the YAML checkout or offer proposals. Proposal editing still needs a protected Git/MR integration before production. The adjacent `../domain-vocabulary` path is for this local workspace only; production must install a released client/tooling package and fetch an immutable artifact by version and digest.

The home page displays the hierarchy: Brokerage is a domain with Accounts and Orders as subdomains. A domain page shows its purpose, owner, boundary, vocabulary, and interactions. In the local workspace, the catalog checks that `POST /orders` exists in the sibling service-owned OpenAPI contract; only a verified operation links to the contract. A missing or unsupported contract is labelled unverified and has no link. This check reads a local file, not a deployment: `sample` does not mean the operation is live, and no endpoint or authentication details are inferred. P&L and shared remain vocabulary-only until their boundaries are documented.

The collapsed **Propose changes** section lets a user propose updates to a domain's owner, purpose, and boundary. API interactions remain service-owned and are not edited there. For top-level domains, the form can also propose a subdomain with its own profile. Approved demo changes apply to the local vocabulary checkout; new subdomains create a child `domain.yaml` and empty `concepts.yaml`, ready to inspect with Git diff, but no MR is created or pushed. The form also proposes primitive concepts (`string`, `integer`, `number`, or `boolean`). New concepts inherit their domain's business owner and require a technical owner. Changing a domain owner does not silently transfer individually owned concepts. It does not create top-level domains or enum concepts, and the configured demo approver is not real identity authorization.

Tests use the checked-in vocabulary fixture and can run with `pytest` after installing both this repo's dependencies and the vocabulary tooling.
