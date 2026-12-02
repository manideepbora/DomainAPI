# Domain vocabulary

Source of truth for approved domain profiles and shared business concepts. Product owners approve semantic changes; engineering maintains validation and release tooling.

## Layout

- `vocabulary/`: versioned domain profiles, concepts, enums, and deprecations.
	A subdomain profile may name its top-level `parent_domain`; the compiler
	validates the parent reference and currently supports one hierarchy level.
	Concept entries distinguish `tech_owner` (engineering steward) from
	`business_owner` (business meaning and approval owner).
- `vocab/`: compiler, validator, catalog renderer, and CLI.
- `tests/fixtures/services/`: sample API contracts used only by tests.
- `ci/`: illustrative reusable GitLab CI component; not verified as a production gate.
- Shared governance and rollout guidance lives in the
	[introduction repository](https://gitlab.com/tradestation/architecture/sandbox/domain-api/introduction/-/blob/main/README.md).

## Local development

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[test]'
pytest
vocab build
```

From this repository, validate a sibling service with
`vocab lint ../brokerage-orders-api` after making its pinned registry artifact
available locally. Use `vocab coverage ../brokerage-orders-api
../other-service-examples/crm-customer-sync` to report on selected service
repositories, or `vocab catalog --with-coverage --services ../brokerage-orders-api`
for a preview with coverage. `vocab diff --base origin/main --specs specs/` runs
from the service repository and compares against that repository's Git history.
Missing specs, base refs, or pinned artifacts fail rather than counting as a
successful validation.

The current registry build is local. Publishing immutable artifacts, enforcing business approval on protected branches, and consuming artifacts from service pipelines must be configured and proven in GitLab before production adoption. Generated output and local databases do not belong in this repository.
