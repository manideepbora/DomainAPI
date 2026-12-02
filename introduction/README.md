# Domain API workspace introduction

This repository is the shared entry point for the domain API initiative. The sibling folders below are independent Git repositories; each has its own owner, branches, CI, and release lifecycle. This introduction repo contains common design and rollout guidance, not canonical vocabulary or application code.

## Repositories

| Repository | Purpose | Start here |
|---|---|---|
| [domain-vocabulary](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-vocabulary/-/blob/main/README.md) | Approved domain profiles and business concepts, plus compiler and validation tooling | [Orders domain profile](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-vocabulary/-/blob/main/vocabulary/domains/orders/v1/domain.yaml) |
| [domain-catalog-service](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-catalog-service/-/blob/main/README.md) | Catalog and proposal-service pilot; future authenticated authoring and publishing app | [Local pilot SOP](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-catalog-service/-/blob/main/docs/BUSINESS-OWNED-SOP.md) |
| [brokerage-orders-api](https://gitlab.com/tradestation/architecture/sandbox/domain-api/brokerage-orders-api/-/blob/main/README.md) | Orders service-owned contract sample | [OpenAPI](https://gitlab.com/tradestation/architecture/sandbox/domain-api/brokerage-orders-api/-/blob/main/specs/orders.openapi.yaml) · [Proto](https://gitlab.com/tradestation/architecture/sandbox/domain-api/brokerage-orders-api/-/blob/main/specs/orders.proto) |
| [other-service-examples](https://gitlab.com/tradestation/architecture/sandbox/domain-api/other-service-examples/-/blob/main/README.md) | CRM and datalake contract fixtures from the POC, not production services | [CRM AsyncAPI](https://gitlab.com/tradestation/architecture/sandbox/domain-api/other-service-examples/-/blob/main/crm-customer-sync/specs/customer.asyncapi.yaml) · [PnL OpenAPI](https://gitlab.com/tradestation/architecture/sandbox/domain-api/other-service-examples/-/blob/main/datalake-consumer/specs/pnl.openapi.yaml) |

For production adoption, real services should each have their own repository. `other-service-examples` is only a temporary fixture grouping; move CRM and datalake contracts into their owning service repositories when those teams adopt the approach.

## Shared guidance

- [Architect hands-on demo](docs/ARCHITECT-DEMO.md)
- [Architecture and ownership model](docs/business-owned-workflow.md)
- [Production rollout checklist and exit gates](docs/PRODUCTION-ROLLOUT.md)

The intended flow is: product owners approve business meaning in `domain-vocabulary`; a released, immutable registry artifact is consumed by the catalog and pinned by each service; teams update their API contracts in their own repositories and upgrade the vocabulary version through reviewed changes. The catalog must not become a second source of truth.

## Navigation note

Links to the sibling repositories use absolute GitLab URLs because GitLab does not resolve relative Markdown links across separate projects; they open the `main` branch on GitLab, so local uncommitted edits in a sibling checkout are not shown. Links to files within this introduction repository stay relative. Use the same convention when adding cross-repository links.

To run the local pilot, check out the five repositories side by side under one `domain-api/` folder and run commands from that folder, as described in the [local pilot SOP](https://gitlab.com/tradestation/architecture/sandbox/domain-api/domain-catalog-service/-/blob/main/docs/BUSINESS-OWNED-SOP.md).

This repository is an orientation/documentation entry point. It does not mean the sibling repositories are a monorepo, nor does it make the current catalog pilot production-ready. See the rollout guide for the required identity, approval, CI enforcement, artifact publishing, and operational gates.
